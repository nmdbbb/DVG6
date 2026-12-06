"""Score reports with the UC8 logistic model held by the CPU worker.

The worker loads trusted weight files (`models/uc8/<version>.joblib`). When the admin has released a
validated UC8 package (`api/.uc8/`), its version is used; otherwise the worker's default weights are.
"""

from __future__ import annotations

import math
import os
from datetime import date

import httpx
import numpy as np
from fastapi import HTTPException
from sqlalchemy import Connection, text

from api import model_store
from api.schemas.uc8 import UC8BatchScores, UC8ModelInfo, UC8Prediction, UC8PredictionRequest
from api.services import uc8
from api.services.query import Filters, predicates

# Cùng quy tắc với analysis/export_uc8_cohort.py: bỏ thuật ngữ nêu thẳng kết cục trước khi đếm.
DIRECT_OUTCOME = (
    r"\m(death|died|dead|fatal|fatality|hospitali[sz]ation|hospitali[sz]ed|hospital admission|"
    r"hospital stay|inpatient|life[- ]threatening|permanent disabilit(y|ies)|disability|disabled|"
    r"birth defect|congenital anomal(y|ies)|emergency (room|department|visit)|intensive care|ICU)\M"
)

FEATURE_SQL = """
with vaccine as (
    select report_key,
           case count(distinct manufacturer) filter (where manufacturer <> 'UNKNOWN')
               when 0 then 'UNKNOWN'
               when 1 then max(manufacturer) filter (where manufacturer <> 'UNKNOWN')
               else 'MULTIPLE'
           end as manufacturer,
           case count(distinct dose_group) filter (where dose_group <> 'UNKNOWN')
               when 0 then 'UNKNOWN'
               when 1 then max(dose_group) filter (where dose_group <> 'UNKNOWN')
               else 'MULTIPLE'
           end as dose
    from (
        select report_key, manufacturer,
               case
                   when trim(dose_series) in ('1', '2', '3') then trim(dose_series)
                   when trim(dose_series) ~ '^[4-9]$|^[1-9][0-9]+$' then '4+'
                   else 'UNKNOWN'
               end as dose_group
        from analytics.mart_surveillance_vaccine_traits
        where vaccine_type = 'COVID19'
    ) rows
    group by report_key
), terms as (
    select report_key, count(*) filter (where symptom !~* :direct_outcome) as symptom_count
    from analytics.mart_report_symptom
    group by report_key
)
select r.report_key, r.age_group, r.sex, v.manufacturer, v.dose,
       case when r.numdays >= 0 then r.numdays end as onset_days,
       coalesce(t.symptom_count, 0) as symptom_count,
       (r.hospital or r.life_threatening or r.disabled or r.died) as recorded_serious
from analytics.mart_report r
join vaccine v using (report_key)
left join terms t using (report_key)
{where}
order by r.report_key
"""


def _worker() -> tuple[str, str]:
    endpoint = os.environ.get("VAERS_UC8_WORKER_URL", "").rstrip("/")
    token = os.environ.get("VAERS_UC8_WORKER_TOKEN")
    if not endpoint or not token:
        raise HTTPException(503, "Chưa cấu hình worker Logistic Regression UC8.")
    return endpoint, token


def _call(method: str, path: str, **kwargs) -> httpx.Response:
    endpoint, token = _worker()
    try:
        reply = httpx.request(
            method,
            f"{endpoint}{path}",
            headers={"Authorization": f"Bearer {token}"},
            timeout=httpx.Timeout(60, connect=3),
            trust_env=False,
            **kwargs,
        )
    except httpx.TimeoutException as exc:
        raise HTTPException(504, "Worker Logistic Regression UC8 không phản hồi kịp.") from exc
    except httpx.HTTPError as exc:
        raise HTTPException(502, "Không kết nối được worker Logistic Regression UC8.") from exc
    if reply.status_code == 409:
        raise HTTPException(409, "Worker UC8 chưa có trọng số của phiên bản này.")
    if reply.status_code == 422:
        detail = reply.json().get("detail")
        if isinstance(detail, str):
            raise HTTPException(422, detail)
    if reply.is_error:
        raise HTTPException(
            502, "Không nhận được kết quả hợp lệ từ worker Logistic Regression UC8."
        )
    return reply


def _released(conn: Connection) -> dict | None:
    """Gói UC8 quản trị viên đã kiểm định và đưa vào sử dụng; None nếu chưa có."""
    try:
        return uc8.load(conn).metadata
    except HTTPException as exc:
        if exc.status_code == 503:
            return None
        raise


def model_info(conn: Connection) -> UC8ModelInfo:
    wanted = model_store.requested("uc8")
    released = None if wanted else _released(conn)
    version = wanted or (released["version"] if released else None)
    params = {"version": version} if version else None
    try:
        return UC8ModelInfo.model_validate(_call("GET", "/model", params=params).json())
    except ValueError as exc:
        raise HTTPException(502, "Worker UC8 trả thông tin mô hình không hợp lệ.") from exc


def predict_uc8(conn: Connection, body: UC8PredictionRequest) -> UC8Prediction:
    released = None if model_store.requested("uc8") else _released(conn)
    version = released["version"] if released else model_info(conn).version
    try:
        prediction = UC8Prediction.model_validate(
            _call("POST", "/predict", json={**body.model_dump(), "version": version}).json()
        )
    except ValueError as exc:
        raise HTTPException(
            502, "Không nhận được kết quả hợp lệ từ worker Logistic Regression UC8."
        ) from exc
    if prediction.version != version or (
        released
        and not math.isclose(prediction.threshold, released["threshold"], rel_tol=0, abs_tol=1e-12)
    ):
        raise HTTPException(409, "Phiên bản hoặc ngưỡng worker UC8 không khớp dashboard.")
    if prediction.predicted_serious_flag != (prediction.score >= prediction.threshold):
        raise HTTPException(502, "Điểm UC8 không khớp nhãn dự đoán.")
    return prediction


def _auc(scores: np.ndarray, labels: np.ndarray) -> float | None:
    """ROC AUC theo hạng (Mann–Whitney), có xử lý điểm bằng nhau."""
    pos, neg = int(labels.sum()), int((~labels).sum())
    if not pos or not neg:
        return None
    order = scores.argsort(kind="mergesort")
    ranks = np.empty(len(scores))
    sorted_scores = scores[order]
    i = 0
    while i < len(scores):
        j = i
        while j + 1 < len(scores) and sorted_scores[j + 1] == sorted_scores[i]:
            j += 1
        ranks[order[i : j + 1]] = (i + j) / 2 + 1
        i = j + 1
    return float((ranks[labels].sum() - pos * (pos + 1) / 2) / (pos * neg))


FEATURE_GROUPS = ("age_group", "sex", "manufacturer", "dose")


def live_summary(conn: Connection, f: Filters) -> dict:
    """Áp mô hình lên báo cáo COVID-19 của kỳ đang xem; nhãn so sánh là cờ nghiêm trọng ghi trong kho."""
    model = model_info(conn)
    clauses, params = predicates(f, "r", symptom_filters_cohort=True)
    where = " where " + " and ".join(clauses) if clauses else ""
    rows = (
        conn.execute(
            text(FEATURE_SQL.format(where=where)), {**params, "direct_outcome": DIRECT_OUTCOME}
        )
        .mappings()
        .all()
    )
    records = [
        {
            "age_group": r["age_group"] or "UNKNOWN",
            "sex": r["sex"] or "UNKNOWN",
            "manufacturer": r["manufacturer"] or "UNKNOWN",
            "dose": r["dose"] or "UNKNOWN",
            "onset_days": r["onset_days"],
            "symptom_count": int(r["symptom_count"]),
        }
        for r in rows
    ]
    scores = np.array(
        (
            UC8BatchScores.model_validate(
                _call(
                    "POST", "/predict/batch", json={"version": model.version, "records": records}
                ).json()
            ).scores
            if records
            else []
        ),
        dtype=float,
    )
    labels = np.array([bool(r["recorded_serious"]) for r in rows], dtype=bool)
    predicted = scores >= model.threshold
    edges = np.linspace(0, 1, 11)
    which = np.clip(np.digitize(scores, edges) - 1, 0, 9)
    bins = [
        {
            "start": float(edges[i]),
            "end": float(edges[i + 1]),
            "reports": int((which == i).sum()),
            "recorded_serious": int(labels[which == i].sum()),
        }
        for i in range(10)
    ]
    levels = []
    for feature in FEATURE_GROUPS:
        values = np.array([rec[feature] for rec in records], dtype=object)
        for category in sorted(set(values.tolist())):
            mask = values == category
            levels.append(
                {
                    "feature": feature,
                    "category": category,
                    "reports": int(mask.sum()),
                    "recorded_serious": int(labels[mask].sum()),
                    "predicted_serious": int(predicted[mask].sum()),
                    "mean_score": float(scores[mask].mean()),
                }
            )
    start: date | None = f.recv_from
    end: date | None = f.recv_to
    return {
        "model": model,
        "start": start,
        "end": end,
        "reports": len(records),
        "recorded_serious": int(labels.sum()),
        "predicted_serious": int(predicted.sum()),
        "mean_score": float(scores.mean()) if len(scores) else None,
        "roc_auc": _auc(scores, labels),
        "confusion_matrix": {
            "tp": int((predicted & labels).sum()),
            "fp": int((predicted & ~labels).sum()),
            "fn": int((~predicted & labels).sum()),
            "tn": int((~predicted & ~labels).sum()),
        },
        "bins": bins,
        "levels": levels,
    }

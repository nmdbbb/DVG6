"""EDA mô hình (quản trị › Mô hình hỗ trợ › EDA mô hình): tái lập cảnh báo lệch phân phối của trang web.

Cùng phép đo với `api/services/model_drift.py`, nhưng đọc kho bằng role `analyst` và đọc tệp mô hình trực tiếp
trong `models/` (không qua API hay worker).

UC8 (logistic kết cục nghiêm trọng)
    Điểm mô hình là P(cờ nghiêm trọng | trường). Trên tập train, logistic có biến giả cho từng nhóm nên với mọi
    nhóm của mỗi trường, tỷ lệ thực tế bằng trung bình điểm (kỳ vọng). Trên dữ liệu mới, mỗi nhóm so thực tế với
    kỳ vọng: kiểm định chi-bình phương (phương sai Σp(1−p)) và mức lệch = trung bình |thực tế − kỳ vọng| theo số
    báo cáo (điểm %). Cần train lại khi p < 0,01 và lệch ≥ 5 điểm; cần xem khi p < 0,05 và lệch ≥ 2 điểm. Tỷ lệ
    chung dùng kiểm định z hai phía. PSI của phân phối đầu vào và KDE chỉ để tham khảo, không tạo cảnh báo.

Phân cụm triệu chứng
    PSI giữa phân phối thuật ngữ (chuẩn hóa) của mẫu train và của khoảng mới: ≥ 0,1 cần xem, ≥ 0,25 train lại.
    Train lại cả khi tỷ lệ báo cáo thiếu thuật ngữ (< 2 thuật ngữ của mô hình) tăng ≥ 10 điểm %.
"""

from __future__ import annotations

import json
from collections import Counter
from datetime import date, timedelta

import joblib
import matplotlib
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.stats import chi2, norm

from analysis.notebook_utils import FIGURES_DIR, find_project_dir, query_df

_BACKEND = matplotlib.get_backend()
from analysis.uc8_logistic import period_features  # noqa: E402
from analysis.uc8_logistic import score as uc8_score  # noqa: E402

matplotlib.use(_BACKEND)  # uc8_logistic đặt Agg cho script; notebook cần backend inline.

MODELS = find_project_dir() / "models"
# Ngưỡng trùng api/services/model_drift.py.
WATCH, RETRAIN = 0.1, 0.25
GAP_WATCH, GAP_RETRAIN = 2.0, 5.0
GAP_P_WATCH, GAP_P_RETRAIN = 0.05, 0.01
INSUFFICIENT_RISE = 0.10
EPS = 1e-4
FEATURES = ("age_group", "sex", "manufacturer", "dose", "onset_group", "symptom_group")
LEVEL_LABEL = {"ok": "Ổn định", "watch": "Cần xem", "retrain": "Cần train lại", "unknown": "—"}
# Cùng quy tắc với api/services/uc8_prediction.py::DIRECT_OUTCOME.
DIRECT_OUTCOME = (
    r"\m(death|died|dead|fatal|fatality|hospitali[sz]ation|hospitali[sz]ed|hospital admission|"
    r"hospital stay|inpatient|life[- ]threatening|permanent disabilit(y|ies)|disability|disabled|"
    r"birth defect|congenital anomal(y|ies)|emergency (room|department|visit)|intensive care|ICU)\M"
)


# ---------------------------------------------------------------- chung


def published(kind: str) -> str:
    """Bản đang công bố (`models/<kind>/PUBLISHED`), không có thì bản cài sẵn (không có `.meta.json`)."""
    folder = MODELS / kind
    pointer = folder / "PUBLISHED"
    if pointer.is_file():
        return pointer.read_text(encoding="utf-8").strip()
    built_in = sorted(
        p.stem for p in folder.glob("*.joblib") if not (folder / f"{p.stem}.meta.json").exists()
    )
    if not built_in:
        raise FileNotFoundError(f"Chưa có mô hình {kind} được công bố trong {folder}")
    return built_in[-1]


def meta(kind: str, version: str) -> dict:
    path = MODELS / kind / f"{version}.meta.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def default_window() -> tuple[date, date]:
    """Khoảng "dữ liệu mới" mặc định của trang: từ đầu tháng thứ hai trước tháng mới nhất tới ngày nhận lớn nhất."""
    latest = query_df("select max(recvdate) as d from analytics.mart_report").item(0, 0)
    start = (latest.replace(day=1) - timedelta(days=1)).replace(day=1)
    return (start - timedelta(days=1)).replace(day=1), latest


def psi(train: dict, current: dict) -> float:
    total = 0.0
    for key in set(train) | set(current):
        t, c = max(train.get(key, 0.0), EPS), max(current.get(key, 0.0), EPS)
        total += (c - t) * np.log(c / t)
    return float(total)


def psi_level(value: float | None) -> str:
    if value is None:
        return "unknown"
    return "retrain" if value >= RETRAIN else "watch" if value >= WATCH else "ok"


def gap_level(effect: float | None, p_value: float | None) -> str:
    if effect is None or p_value is None:
        return "unknown"
    if p_value < GAP_P_RETRAIN and effect >= GAP_RETRAIN:
        return "retrain"
    if p_value < GAP_P_WATCH and effect >= GAP_WATCH:
        return "watch"
    return "ok"


# ---------------------------------------------------------------- UC8


def uc8_rows(start: date | None = None, end: date | None = None) -> pd.DataFrame:
    """Đặc trưng UC8 của mọi báo cáo COVID-19 (cùng SQL với API), kèm ngày nhận và cờ nghiêm trọng ghi nhận."""
    where = "where r.recvdate between %s and %s" if start else ""
    frame = query_df(
        f"""
        with vaccine as (
            select report_key,
                   case count(distinct manufacturer) filter (where manufacturer <> 'UNKNOWN')
                       when 0 then 'UNKNOWN'
                       when 1 then max(manufacturer) filter (where manufacturer <> 'UNKNOWN')
                       else 'MULTIPLE' end as manufacturer,
                   case count(distinct dose_group) filter (where dose_group <> 'UNKNOWN')
                       when 0 then 'UNKNOWN'
                       when 1 then max(dose_group) filter (where dose_group <> 'UNKNOWN')
                       else 'MULTIPLE' end as dose
            from (
                select report_key, manufacturer,
                       case when trim(dose_series) in ('1', '2', '3') then trim(dose_series)
                            when trim(dose_series) ~ '^[4-9]$|^[1-9][0-9]+$' then '4+'
                            else 'UNKNOWN' end as dose_group
                from analytics.mart_surveillance_vaccine_traits
                where vaccine_type = 'COVID19'
            ) rows
            group by report_key
        ), terms as (
            select report_key, count(*) filter (where symptom !~* %s) as symptom_count
            from analytics.mart_report_symptom group by report_key
        )
        select r.report_key, r.recvdate, r.age_group, r.sex, v.manufacturer, v.dose,
               case when r.numdays >= 0 then r.numdays end as onset_days,
               coalesce(t.symptom_count, 0) as symptom_count,
               (r.hospital or r.life_threatening or r.disabled or r.died) as serious
        from analytics.mart_report r
        join vaccine v using (report_key)
        left join terms t using (report_key)
        {where}
    """,
        [DIRECT_OUTCOME, *([start, end] if start else [])],
    )
    frame = pd.DataFrame(frame.to_dict(as_series=False))
    frame["recvdate"] = pd.to_datetime(frame["recvdate"])
    frame["serious"] = frame["serious"].fillna(False).astype(bool)
    return frame


def score_rows(frame: pd.DataFrame, version: str | None = None) -> tuple[str, dict, pd.DataFrame]:
    """Chấm điểm bằng trọng số đã lưu; thêm cột nhóm (onset_group, symptom_group) giống lúc train."""
    version = version or published("uc8")
    bundle = joblib.load(MODELS / "uc8" / f"{version}.joblib")
    out = frame.copy()
    out["score"] = uc8_score(bundle, frame)["serious_flag_score"].to_numpy()
    groups = period_features(frame)
    for name in FEATURES:
        out[name] = groups[name].to_numpy()
    return version, bundle, out


def _gap(rows: pd.DataFrame) -> dict:
    n = len(rows)
    observed, expected = rows["serious"].sum(), rows["score"].sum()
    variance = (rows["score"] * (1 - rows["score"])).sum()
    return {
        "reports": n,
        "observed_rate": observed / n if n else None,
        "expected_rate": expected / n if n else None,
        "z": (observed - expected) / np.sqrt(variance) if variance > 0 else None,
    }


def conditional(rows: pd.DataFrame, feature: str) -> tuple[dict, pd.DataFrame]:
    """Lệch của P(cờ | trường) trên một nhóm báo cáo: bảng theo nhóm, mức lệch, p-value và trạng thái."""
    cells = pd.DataFrame([{"category": c, **_gap(g)} for c, g in rows.groupby(feature)])
    valid = cells["z"].notna()
    df = int(valid.sum())
    p_value = float(chi2.sf((cells.loc[valid, "z"] ** 2).sum(), df)) if df else None
    effect = (
        float(
            (cells["reports"] * (cells["observed_rate"] - cells["expected_rate"]).abs()).sum()
            / len(rows)
            * 100
        )
        if len(rows)
        else None
    )
    return {
        "feature": feature,
        "effect": effect,
        "p_value": p_value,
        "level": gap_level(effect, p_value),
    }, cells


def uc8_drift(start: date, end: date, version: str | None = None) -> dict:
    """Tương đương `GET /admin/models/uc8/drift`: tổng quan, lệch theo trường, dòng thời gian theo tháng, PSI đầu vào."""
    version, bundle, rows = score_rows(uc8_rows(), version)
    first = rows["recvdate"].max().to_period("M").to_timestamp() - pd.DateOffset(months=23)
    rows = rows[rows["recvdate"] >= first]
    window = rows[rows["recvdate"].between(pd.Timestamp(start), pd.Timestamp(end))]

    overall = _gap(window)
    overall_effect = (
        abs(overall["observed_rate"] - overall["expected_rate"]) * 100 if len(window) else None
    )
    overall_p = float(2 * norm.sf(abs(overall["z"]))) if overall["z"] is not None else None
    summary, cells = [], {}
    for name in FEATURES:
        result, table = conditional(window, name)
        summary.append(result)
        cells[name] = table
    by_feature = pd.DataFrame(summary)
    by_feature["status"] = by_feature["level"].map(LEVEL_LABEL)

    timeline = []
    for month, items in rows.groupby(rows["recvdate"].dt.to_period("M")):
        gap = _gap(items)
        worst = max((conditional(items, n)[0] for n in FEATURES), key=lambda c: c["effect"] or 0)
        timeline.append(
            {
                "month": str(month),
                "reports": gap["reports"],
                "observed_rate": gap["observed_rate"],
                "expected_rate": gap["expected_rate"],
                "effect": worst["effect"],
                "feature": worst["feature"],
                "level": worst["level"],
            }
        )

    profile = (bundle.get("density") or {}).get("profile") or {}
    inputs = (
        pd.DataFrame(
            [
                {
                    "feature": n,
                    "psi": psi(
                        profile.get(n, {}), window[n].value_counts(normalize=True).to_dict()
                    ),
                }
                for n in FEATURES
            ]
        )
        if profile
        else pd.DataFrame()
    )
    levels = [*by_feature["level"], gap_level(overall_effect, overall_p)]
    status = "retrain" if "retrain" in levels else "watch" if "watch" in levels else "ok"
    return {
        "version": version,
        "trained": meta("uc8", version).get("window"),
        "start": start,
        "end": end,
        "status": LEVEL_LABEL[status],
        "reports": len(window),
        "observed_rate": overall["observed_rate"],
        "expected_rate": overall["expected_rate"],
        "effect": overall_effect,
        "p_value": overall_p,
        "conditional": by_feature,
        "cells": cells,
        "timeline": pd.DataFrame(timeline),
        "inputs": inputs,
    }


def plot_uc8(result: dict, save: bool = True) -> None:
    """Hai biểu đồ như trang web: thực tế và kỳ vọng theo tháng; thực tế và kỳ vọng theo nhóm của từng trường."""
    timeline = result["timeline"]
    fig, ax = plt.subplots(figsize=(10, 3.2))
    x = range(len(timeline))
    ax.plot(
        x,
        timeline["expected_rate"] * 100,
        color="#8a8a8a",
        marker="o",
        mfc="white",
        label="Mô hình kỳ vọng",
    )
    ax.plot(x, timeline["observed_rate"] * 100, color="#c0392b", marker="o", label="Thực tế")
    start, end = pd.Period(result["start"], "M"), pd.Period(result["end"], "M")
    inside = [i for i, m in enumerate(timeline["month"]) if start <= pd.Period(m, "M") <= end]
    if inside:
        ax.axvspan(
            inside[0] - 0.5, inside[-1] + 0.5, color="#2f6fb5", alpha=0.08, label="Khoảng đang xem"
        )
    ax.set_xticks(
        list(x),
        [pd.Period(m).strftime("%m/%y") for m in timeline["month"]],
        rotation=45,
        fontsize=8,
    )
    ax.set_ylabel("% báo cáo có cờ nghiêm trọng")
    ax.set_title("P(cờ nghiêm trọng): thực tế so với mô hình theo tháng")
    ax.legend(frameon=False, fontsize=8)
    fig.tight_layout()
    if save:
        fig.savefig(FIGURES_DIR / "model_eda_uc8_timeline.png", dpi=150)
    plt.show()

    fig, axes = plt.subplots(2, 3, figsize=(13, 7))
    for ax, (_, row) in zip(axes.flat, result["conditional"].iterrows(), strict=True):
        table = result["cells"][row["feature"]].sort_values("category")
        y = range(len(table))
        ax.hlines(y, table["expected_rate"] * 100, table["observed_rate"] * 100, color="#bbbbbb")
        ax.scatter(
            table["expected_rate"] * 100, y, facecolor="white", edgecolor="#8a8a8a", zorder=3
        )
        ax.scatter(table["observed_rate"] * 100, y, color="#c0392b", zorder=3)
        ax.set_yticks(list(y), table["category"], fontsize=8)
        ax.set_title(
            f"{row['feature']}: lệch {row['effect']:.1f} điểm · {row['status']}", fontsize=10
        )
    fig.suptitle("P(cờ | trường) trong khoảng đang xem: ○ kỳ vọng, ● thực tế")
    fig.tight_layout()
    if save:
        fig.savefig(FIGURES_DIR / "model_eda_uc8_conditional.png", dpi=150)
    plt.show()


# ---------------------------------------------------------------- phân cụm


def _term_stats(reports: list[list[str]]) -> tuple[dict, float]:
    n = max(len(reports), 1)
    counts = Counter(t for hits in reports for t in hits)
    return {t: c / n for t, c in counts.items()}, sum(len(h) < 2 for h in reports) / n


def _normalized(share: dict) -> dict:
    total = sum(share.values()) or 1
    return {t: v / total for t, v in share.items()}


def clusters_drift(start: date, end: date, version: str | None = None) -> dict:
    """Tương đương `GET /admin/models/clusters/drift`."""
    version = version or published("clusters")
    model = json.loads((MODELS / "clusters" / f"{version}.json").read_text(encoding="utf-8"))
    profile = meta("clusters", version).get("profile")
    if not profile:
        raise ValueError(
            "Bản phân cụm này không có profile train trong .meta.json; dùng trang web để xem drift."
        )
    terms = model["feature_terms"]
    frame = query_df(
        """
        with r as (select report_key, to_char(recvdate, 'YYYY-MM') as month from analytics.mart_report)
        select r.month, array_remove(array_agg(distinct s.symptom) filter (where s.symptom = any(%s)), null) as hits
        from r left join analytics.mart_report_symptom s using (report_key)
        group by r.report_key, r.month
    """,
        [terms],
    )
    frame = pd.DataFrame(frame.to_dict(as_series=False))
    frame["hits"] = frame["hits"].map(lambda h: list(h) if h is not None else [])
    months = sorted(frame["month"].unique())[-24:]
    inside = frame[frame["month"].between(start.strftime("%Y-%m"), end.strftime("%Y-%m"))]

    train_norm = _normalized(profile["term_share"])
    share, insufficient = _term_stats(inside["hits"].tolist())
    value = psi(train_norm, _normalized(share)) if len(inside) else None
    rise = insufficient - profile["insufficient_share"]
    status = (
        "retrain"
        if psi_level(value) == "retrain" or rise >= INSUFFICIENT_RISE
        else psi_level(value)
    )
    movers = pd.DataFrame(
        [
            {"term": t, "train": profile["term_share"].get(t, 0.0), "current": share.get(t, 0.0)}
            for t in set(profile["term_share"]) | set(share)
        ]
    )
    movers = movers.reindex(
        (movers["current"] - movers["train"]).abs().sort_values(ascending=False).index
    ).head(12)
    timeline = []
    for month in months:
        s, miss = _term_stats(frame.loc[frame["month"] == month, "hits"].tolist())
        timeline.append(
            {"month": month, "psi": psi(train_norm, _normalized(s)), "insufficient_share": miss}
        )
    return {
        "version": version,
        "trained": meta("clusters", version).get("window"),
        "start": start,
        "end": end,
        "status": LEVEL_LABEL[status],
        "reports": len(inside),
        "psi": value,
        "train_insufficient_share": profile["insufficient_share"],
        "current_insufficient_share": insufficient,
        "terms": movers,
        "timeline": pd.DataFrame(timeline),
    }


def plot_clusters(result: dict, save: bool = True) -> None:
    timeline = result["timeline"]
    fig, (left, right) = plt.subplots(1, 2, figsize=(13, 4), gridspec_kw={"width_ratios": [1.2, 1]})
    x = range(len(timeline))
    left.plot(x, timeline["psi"], color="#2f6fb5", marker="o")
    left.axhline(WATCH, color="#d68910", ls="--", lw=1, label=f"Cần xem {WATCH}")
    left.axhline(RETRAIN, color="#c0392b", ls="--", lw=1, label=f"Train lại {RETRAIN}")
    left.set_xticks(
        list(x),
        [pd.Period(m).strftime("%m/%y") for m in timeline["month"]],
        rotation=45,
        fontsize=8,
    )
    left.set_title("PSI phân phối thuật ngữ so với mẫu train, theo tháng")
    left.legend(frameon=False, fontsize=8)

    terms = result["terms"].iloc[::-1]
    y = range(len(terms))
    right.hlines(y, terms["train"] * 100, terms["current"] * 100, color="#bbbbbb")
    right.scatter(
        terms["train"] * 100, y, facecolor="white", edgecolor="#8a8a8a", zorder=3, label="Mẫu train"
    )
    right.scatter(terms["current"] * 100, y, color="#2f6fb5", zorder=3, label="Khoảng đang xem")
    right.set_yticks(list(y), terms["term"], fontsize=8)
    right.set_xlabel("% báo cáo có thuật ngữ")
    right.set_title("Thuật ngữ thay đổi nhiều nhất")
    right.legend(frameon=False, fontsize=8)
    fig.tight_layout()
    if save:
        fig.savefig(FIGURES_DIR / "model_eda_clusters.png", dpi=150)
    plt.show()

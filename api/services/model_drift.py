"""Lệch phân phối giữa dữ liệu train của mô hình đang công bố và dữ liệu mới trong kho.

UC8: cảnh báo dựa trên lệch của P(cờ nghiêm trọng | các trường). Mô hình là P train(cờ | trường); trên dữ liệu
mới, mỗi nhóm của mỗi trường so tỷ lệ thực tế với tỷ lệ mô hình kỳ vọng (chi-bình phương + mức lệch điểm %).
PSI của phân phối đầu vào chỉ để tham khảo.
Phân cụm: PSI trên phân phối thuật ngữ (< 0,1 ổn định, 0,1–0,25 theo dõi, ≥ 0,25 train lại) và tỷ lệ báo cáo
thiếu thuật ngữ.
"""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from datetime import date, timedelta
from typing import Literal

import numpy as np
from scipy.stats import chi2 as chi2_dist
from scipy.stats import norm
from sqlalchemy import Connection, text

from api import model_store
from api.services.symptom_clusters import artifact
from api.services.uc8_prediction import DIRECT_OUTCOME, FEATURE_SQL, _auc, _call, model_info

WATCH, RETRAIN = 0.1, 0.25
# Lệch của P(cờ nghiêm trọng | trường): cần vừa có ý nghĩa thống kê vừa đủ lớn (điểm %).
GAP_WATCH, GAP_RETRAIN = 2.0, 5.0
GAP_P_WATCH, GAP_P_RETRAIN = 0.05, 0.01
INSUFFICIENT_RISE = 0.10
EPS = 1e-4
MONTHS = 24
Status = Literal["ok", "watch", "retrain", "unknown"]
UC8_FEATURES = ("age_group", "sex", "manufacturer", "dose", "onset_group", "symptom_group")


def psi(train: dict[str, float], current: dict[str, float]) -> float:
    total = 0.0
    for key in set(train) | set(current):
        t, c = max(train.get(key, 0.0), EPS), max(current.get(key, 0.0), EPS)
        total += (c - t) * math.log(c / t)
    return total


def level(value: float | None) -> str:
    if value is None:
        return "unknown"
    return "retrain" if value >= RETRAIN else "watch" if value >= WATCH else "ok"


def shares(values) -> dict[str, float]:
    counts = Counter(values)
    n = sum(counts.values()) or 1
    return {str(k): v / n for k, v in counts.items()}


def default_window(conn: Connection) -> tuple[date, date] | None:
    latest = conn.execute(text("select max(recvdate) from analytics.mart_report")).scalar()
    if not latest:
        return None
    start = (latest.replace(day=1) - timedelta(days=1)).replace(day=1)
    start = (start - timedelta(days=1)).replace(day=1)
    return start, latest


def _months(conn: Connection) -> tuple[date, date] | None:
    row = conn.execute(text("select min(recvdate), max(recvdate) from analytics.mart_report")).one()
    if not row[1]:
        return None
    first = max(row[0], (row[1].replace(day=1) - timedelta(days=31 * (MONTHS - 1))).replace(day=1))
    return first.replace(day=1), row[1]


def _kde(values: np.ndarray, grid: np.ndarray) -> list[float]:
    """Gaussian KDE băng thông Scott, phản xạ tại 0 (giống lúc train)."""
    values = values[np.isfinite(values)]
    if len(values) < 2 or np.ptp(values) == 0:
        return [0.0] * len(grid)
    bandwidth = values.std(ddof=1) * len(values) ** (-1 / 5)

    def at(points: np.ndarray) -> np.ndarray:
        z = (points[:, None] - values[None, :]) / bandwidth
        return np.exp(-0.5 * z * z).sum(axis=1) / (len(values) * bandwidth * math.sqrt(2 * math.pi))

    return np.round(at(grid) + at(-grid), 8).tolist()


# ---------------------------------------------------------------------------- UC8


def _onset_group(days) -> str:
    if days is None or days < 0 or days > 365:
        return "UNKNOWN"
    return "0-1" if days <= 1 else "2-7" if days <= 7 else "8-30" if days <= 30 else "31-365"


def _symptom_group(count: int) -> str:
    return "0-2" if count <= 2 else "3-5" if count <= 5 else "6-9" if count <= 9 else "10+"


def _uc8_rows(conn: Connection, start: date, end: date) -> list[dict]:
    rows = (
        conn.execute(
            text(
                FEATURE_SQL.replace(
                    "select r.report_key,", "select r.report_key, r.recvdate,", 1
                ).format(where=" where r.recvdate between :start and :end")
            ),
            {"direct_outcome": DIRECT_OUTCOME, "start": start, "end": end},
        )
        .mappings()
        .all()
    )
    out = []
    for r in rows:
        sex = (r["sex"] or "UNKNOWN").strip().upper()
        row = {
            "recvdate": r["recvdate"],
            "age_group": (r["age_group"] or "UNKNOWN").strip().upper() or "UNKNOWN",
            "sex": sex if sex in ("F", "M") else "UNKNOWN",
            "manufacturer": (r["manufacturer"] or "UNKNOWN").strip().upper() or "UNKNOWN",
            "dose": (r["dose"] or "UNKNOWN").strip().upper() or "UNKNOWN",
            "onset_days": r["onset_days"],
            "symptom_count": int(r["symptom_count"]),
            "serious": bool(r["recorded_serious"]),
        }
        row["onset_group"] = _onset_group(row["onset_days"])
        row["symptom_group"] = _symptom_group(row["symptom_count"])
        out.append(row)
    return out


def _score(version: str, rows: list[dict]) -> None:
    """Điểm mô hình = P(cờ nghiêm trọng | các trường) mà mô hình học từ tập train."""
    keys = ("age_group", "sex", "manufacturer", "dose", "onset_days", "symptom_count")
    for i in range(0, len(rows), 100_000):
        chunk = rows[i : i + 100_000]
        scores = _call(
            "POST",
            "/predict/batch",
            json={"version": version, "records": [{k: r[k] for k in keys} for r in chunk]},
        ).json()["scores"]
        for r, p in zip(chunk, scores, strict=True):
            r["score"] = float(p)


def _gap(rows: list[dict]) -> dict:
    """Thực tế so với kỳ vọng của mô hình trên một nhóm báo cáo."""
    n = len(rows)
    observed = sum(r["serious"] for r in rows)
    expected = sum(r["score"] for r in rows)
    variance = sum(r["score"] * (1 - r["score"]) for r in rows)
    return {
        "reports": n,
        "observed": observed,
        "expected": expected,
        "observed_rate": observed / n if n else None,
        "expected_rate": expected / n if n else None,
        "z": (observed - expected) / math.sqrt(variance) if variance > 0 else None,
    }


def _conditional(rows: list[dict], feature: str) -> dict:
    """Lệch của P(cờ | trường): mỗi nhóm so tỷ lệ thực tế với tỷ lệ mô hình kỳ vọng (trên train hai số này bằng nhau
    với mọi nhóm, do logistic có biến giả cho từng nhóm). Kiểm định chi-bình phương trên các nhóm; mức lệch là trung
    bình |thực tế − kỳ vọng| (điểm %) theo trọng số số báo cáo."""
    groups: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        groups[r[feature]].append(r)
    cells = sorted(
        ({"category": c, **_gap(g)} for c, g in groups.items()), key=lambda c: c["category"]
    )
    chi2 = sum(c["z"] ** 2 for c in cells if c["z"] is not None)
    df = sum(1 for c in cells if c["z"] is not None)
    n = len(rows)
    effect = (
        sum(c["reports"] * abs(c["observed_rate"] - c["expected_rate"]) for c in cells) / n * 100
        if n
        else None
    )
    p_value = float(chi2_dist.sf(chi2, df)) if df else None
    return {
        "feature": feature,
        "effect": effect,
        "p_value": p_value,
        "level": _gap_level(effect, p_value),
        "categories": cells,
    }


def _gap_level(effect: float | None, p_value: float | None) -> Status:
    if effect is None or p_value is None:
        return "unknown"
    if p_value < GAP_P_RETRAIN and effect >= GAP_RETRAIN:
        return "retrain"
    if p_value < GAP_P_WATCH and effect >= GAP_WATCH:
        return "watch"
    return "ok"


def uc8_drift(conn: Connection, start: date, end: date) -> dict:
    info = model_info(conn)
    meta = model_store.meta("uc8", info.version)
    density = info.density.model_dump() if info.density else None
    profile = (density or {}).get("profile")
    span = _months(conn)
    first = min(start, span[0]) if span else start
    rows = _uc8_rows(conn, first, max(end, span[1]) if span else end)
    if rows:
        _score(info.version, rows)
    window = [r for r in rows if start <= r["recvdate"] <= end]

    overall = _gap(window)
    overall_effect = (
        abs(overall["observed_rate"] - overall["expected_rate"]) * 100 if window else None
    )
    overall_p = float(2 * norm.sf(abs(overall["z"]))) if overall["z"] is not None else None
    conditional = [_conditional(window, name) for name in UC8_FEATURES] if window else []

    reasons = []
    if _gap_level(overall_effect, overall_p) == "retrain":
        reasons.append(
            f"Tỷ lệ nghiêm trọng thực tế {overall['observed_rate']:.1%} so với mô hình kỳ vọng "
            f"{overall['expected_rate']:.1%}."
        )
    worst = sorted((c for c in conditional if c["level"] == "retrain"), key=lambda c: -c["effect"])[
        :2
    ]
    reasons.extend(
        f"P(cờ | {c['feature']}) lệch {c['effect']:.1f} điểm % so với mô hình." for c in worst
    )
    levels = [c["level"] for c in conditional] + [_gap_level(overall_effect, overall_p)]
    status: Status = (
        "retrain" if reasons else "watch" if "watch" in levels else "ok" if window else "unknown"
    )
    if status == "watch":
        reasons.extend(
            f"P(cờ | {c['feature']}) bắt đầu lệch ({c['effect']:.1f} điểm %)."
            for c in conditional
            if c["level"] == "watch"
        )

    timeline = []
    by_month: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        if not span or r["recvdate"] >= span[0]:
            by_month[r["recvdate"].strftime("%Y-%m")].append(r)
    for month in sorted(by_month):
        items = by_month[month]
        gap = _gap(items)
        worst = max(
            (_conditional(items, name) for name in UC8_FEATURES), key=lambda c: c["effect"] or 0
        )
        timeline.append(
            {
                "month": month,
                "reports": gap["reports"],
                "observed_rate": gap["observed_rate"],
                "expected_rate": gap["expected_rate"],
                "effect": worst["effect"],
                "feature": worst["feature"],
                "level": worst["level"],
                "psi": (
                    max(
                        (
                            psi(profile.get(n, {}), shares(i[n] for i in items))
                            for n in UC8_FEATURES
                        ),
                        default=None,
                    )
                    if profile
                    else None
                ),
            }
        )

    # Phân phối đầu vào (covariate shift): chỉ để tham khảo, không tạo cảnh báo.
    inputs, curves = [], []
    if profile:
        for name in UC8_FEATURES:
            current = shares(r[name] for r in window)
            value = psi(profile.get(name, {}), current) if window else None
            inputs.append(
                {
                    "feature": name,
                    "psi": value,
                    "level": level(value),
                    "train": profile.get(name, {}),
                    "current": current,
                }
            )
        train_rate = density["serious"] / max(density["reports"], 1)
        for name in ("onset_days", "symptom_count"):
            f = density["features"].get(name)
            if not f or f["kind"] != "kde":
                continue
            grid = np.array(f["x"], dtype=float)
            train = (
                train_rate * np.array(f["serious"]) + (1 - train_rate) * np.array(f["other"])
            ).round(8)
            cap = 365 if name == "onset_days" else math.inf
            values = np.array(
                [r[name] for r in window if r[name] is not None and 0 <= r[name] <= cap],
                dtype=float,
            )
            curves.append(
                {
                    "feature": name,
                    "x": f["x"],
                    "train": train.tolist(),
                    "current": _kde(values, grid),
                }
            )

    train_auc = ((meta.get("splits") or {}).get("test") or {}).get("roc_auc")
    auc = (
        _auc(
            np.array([r["score"] for r in window]),
            np.array([r["serious"] for r in window], dtype=bool),
        )
        if window
        else None
    )
    return {
        "version": info.version,
        "trained": meta.get("window"),
        "label": (meta.get("label") or {}).get("definition"),
        "start": start,
        "end": end,
        "available": True,
        "status": status,
        "reasons": reasons,
        "reports": len(window),
        "observed_rate": overall["observed_rate"],
        "expected_rate": overall["expected_rate"],
        "effect": overall_effect,
        "p_value": overall_p,
        "train_auc": train_auc,
        "current_auc": auc,
        "conditional": conditional,
        "timeline": timeline,
        "features": inputs,
        "curves": curves,
    }


# ---------------------------------------------------------------------------- clusters


def _cluster_profile(conn: Connection, model: dict) -> dict:
    """Phân phối thuật ngữ của mẫu train: từ metadata lúc train, không có thì tính lại từ báo cáo trong mẫu."""
    saved = model_store.meta("clusters", model["version"]).get("profile")
    if saved:
        return saved
    keys = [row[0] for row in model["assignments"]]
    counts = conn.execute(
        text(
            """
        select symptom, count(distinct report_key) from analytics.mart_report_symptom
        where report_key = any(:keys) and symptom = any(:terms) group by symptom
    """
        ),
        {"keys": keys, "terms": model["feature_terms"]},
    ).all()
    n = max(len(keys), 1)
    labels = [row[1] for row in model["assignments"]]
    return {
        "reports": len(keys),
        "term_share": {t: c / n for t, c in counts},
        "insufficient_share": sum(1 for x in labels if x == -2) / n,
    }


def _cluster_window(conn: Connection, terms: list[str], start: date, end: date) -> list[dict]:
    """Theo tháng: số báo cáo, số báo cáo thiếu thuật ngữ (< 2 thuật ngữ của mô hình) và số báo cáo có từng thuật ngữ."""
    rows = conn.execute(
        text(
            """
        with r as (
            select report_key, to_char(recvdate, 'YYYY-MM') as month from analytics.mart_report
            where recvdate between :start and :end
        ), t as (
            select s.report_key, array_agg(distinct s.symptom) filter (where s.symptom = any(:terms)) as hits
            from analytics.mart_report_symptom s join r using (report_key) group by s.report_key
        )
        select r.month, coalesce(t.hits, '{}') as hits from r left join t using (report_key)
    """
        ),
        {"start": start, "end": end, "terms": terms},
    ).all()
    by_month: dict[str, list[list[str]]] = defaultdict(list)
    for month, hits in rows:
        by_month[month].append(hits)
    return [{"month": m, "reports": by_month[m]} for m in sorted(by_month)]


def _term_stats(reports: list[list[str]]) -> tuple[dict[str, float], float]:
    n = max(len(reports), 1)
    counts = Counter(term for hits in reports for term in hits)
    return {t: c / n for t, c in counts.items()}, sum(1 for hits in reports if len(hits) < 2) / n


def _normalized(term_share: dict[str, float]) -> dict[str, float]:
    total = sum(term_share.values()) or 1
    return {t: v / total for t, v in term_share.items()}


def clusters_drift(conn: Connection, start: date, end: date) -> dict:
    model = artifact(conn)
    version = model["version"]
    meta = model_store.meta("clusters", version)
    profile = _cluster_profile(conn, model)
    terms = model["feature_terms"]
    window = [
        hits for month in _cluster_window(conn, terms, start, end) for hits in month["reports"]
    ]
    current_share, insufficient = _term_stats(window)
    value = psi(_normalized(profile["term_share"]), _normalized(current_share)) if window else None
    train_insufficient = profile.get("insufficient_share")
    movers = sorted(
        (
            {
                "term": t,
                "train": profile["term_share"].get(t, 0.0),
                "current": current_share.get(t, 0.0),
            }
            for t in set(profile["term_share"]) | set(current_share)
        ),
        key=lambda r: abs(r["current"] - r["train"]),
        reverse=True,
    )[:12]
    reasons = []
    if level(value) == "retrain":
        reasons.append(f"Phân phối thuật ngữ lệch nặng (PSI {value:.2f}).")
    if (
        window
        and train_insufficient is not None
        and insufficient - train_insufficient >= INSUFFICIENT_RISE
    ):
        reasons.append(
            f"Báo cáo thiếu thuật ngữ tăng từ {train_insufficient:.0%} lên {insufficient:.0%}."
        )
    status = "retrain" if reasons else level(value)
    if status == "watch":
        reasons.append(f"Phân phối thuật ngữ bắt đầu lệch (PSI {value:.2f}).")

    timeline = []
    span = _months(conn)
    if span:
        train_norm = _normalized(profile["term_share"])
        for month in _cluster_window(conn, terms, *span):
            share, miss = _term_stats(month["reports"])
            timeline.append(
                {
                    "month": month["month"],
                    "reports": len(month["reports"]),
                    "psi": psi(train_norm, _normalized(share)),
                    "insufficient_share": miss,
                }
            )
    return {
        "version": version,
        "trained": meta.get("window")
        or {"start": model["sample"]["start"], "end": model["sample"]["end"]},
        "start": start,
        "end": end,
        "available": True,
        "status": status,
        "reasons": reasons,
        "reports": len(window),
        "train_reports": profile.get("reports"),
        "psi": value,
        "train_insufficient_share": train_insufficient,
        "current_insufficient_share": insufficient if window else None,
        "terms": movers,
        "timeline": timeline,
    }

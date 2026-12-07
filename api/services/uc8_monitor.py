"""Retrospective UC8 performance and feature distributions by received date."""

from dataclasses import replace
from datetime import date

import numpy as np
from fastapi import HTTPException
from sqlalchemy import Connection

from api.services.query import Filters
from api.services.uc8 import UC8Snapshot, _scope_indices


def _dimensions(artifact: UC8Snapshot) -> dict:
    labels = artifact.metadata.get("monitor_features")
    if not labels or "score" not in artifact.arrays:
        raise HTTPException(503, "Phiên bản UC8 này chưa có dữ liệu theo dõi.")
    return labels


def _average_precision(actual, scores):
    if not actual.any() or actual.all():
        return None
    order = np.argsort(-scores, kind="stable")
    ranked = scores[order]
    stops = np.r_[np.flatnonzero(ranked[1:] != ranked[:-1]), len(ranked) - 1]
    cumulative = np.cumsum(actual[order])[stops]
    return float((np.diff(np.r_[0, cumulative]) * cumulative / (stops + 1)).sum() / actual.sum())


def _divergence(baseline, current) -> float | None:
    if not baseline.sum() or not current.sum():
        return None
    left, right = baseline / baseline.sum(), current / current.sum()
    midpoint = (left + right) / 2
    contributions = []
    for source in (left, right):
        active = source > 0
        contributions.append((source[active] * np.log2(source[active] / midpoint[active])).sum())
    return float(np.clip(sum(contributions) / 2, 0, 1))


def _window(artifact: UC8Snapshot, name: str):
    item = artifact.metadata["splits"][name]
    return date.fromisoformat(item["first_received"]), date.fromisoformat(item["last_received"])


def summarize_monitor(conn: Connection, artifact: UC8Snapshot, f: Filters) -> dict:
    dimensions = _dimensions(artifact)
    train_from, train_to = _window(artifact, "train")
    test_from, test_to = _window(artifact, "test")
    current = _scope_indices(conn, artifact, f)
    baseline = _scope_indices(conn, artifact, replace(f, recv_from=train_from, recv_to=train_to))
    day = artifact.arrays["day"][current]
    month = day.astype("datetime64[M]")
    actual = artifact.arrays["outcome_mask"][current] != 0
    predicted = artifact.arrays["predicted"][current]
    scores = artifact.arrays["score"][current]
    heldout = (day >= np.datetime64(test_from)) & (day <= np.datetime64(test_to))
    series = []
    for bucket in np.unique(month):
        in_month = month == bucket
        eligible = in_month & heldout
        observed, estimate = actual[eligible], predicted[eligible]
        correct = int((observed & estimate).sum())
        series.append(
            {
                "month": str(bucket.astype("datetime64[D]")),
                "reports": int(in_month.sum()),
                "observed": int(actual[in_month].sum()),
                "predicted": int(predicted[in_month].sum()),
                "test_reports": len(observed),
                "test_precision": correct / int(estimate.sum()) if estimate.any() else None,
                "test_recall": correct / int(observed.sum()) if observed.any() else None,
                "test_ap": (
                    _average_precision(observed, scores[eligible]) if len(observed) else None
                ),
                "test_brier": (
                    float(np.mean((scores[eligible] - observed) ** 2)) if len(observed) else None
                ),
            }
        )

    shifts = []
    for name, labels in dimensions.items():
        levels = artifact.arrays[name]
        left = np.bincount(levels[baseline], minlength=len(labels))
        right = np.bincount(levels[current], minlength=len(labels))
        shifts.append(
            {
                "feature": name,
                "divergence": _divergence(left, right),
                "levels": [
                    {"label": label, "baseline": int(left[i]), "current": int(right[i])}
                    for i, label in enumerate(labels)
                    if left[i] or right[i]
                ],
            }
        )
    return {
        "version": artifact.metadata["version"],
        "threshold": artifact.metadata["threshold"],
        "baseline": {"start": train_from, "end": train_to, "reports": len(baseline)},
        "current": {
            "start": f.recv_from or artifact.metadata["start"],
            "end": f.recv_to or artifact.metadata["end"],
            "reports": len(current),
        },
        "test": {"start": test_from, "end": test_to, "reports": int(heldout.sum())},
        "months": series,
        "shifts": shifts,
    }


def contributors(
    conn: Connection, artifact: UC8Snapshot, f: Filters, feature: str, value: str, page: int
) -> dict:
    levels = _dimensions(artifact)[feature]
    if value not in levels:
        raise HTTPException(422, "Không có giá trị đặc trưng này trong UC8.")
    scope = _scope_indices(conn, artifact, f)
    selected = scope[artifact.arrays[feature][scope] == levels.index(value)]
    days = artifact.arrays["day"]
    order = np.lexsort((artifact.keys[selected], days[selected]))[::-1]
    indices = selected[order[(page - 1) * 25 : page * 25]]
    keys = artifact.keys[indices].tolist()
    flags = artifact.flags_for(keys)
    return {
        "total": len(selected),
        "reports": [
            {
                "report_key": key,
                "received": str(days[index]),
                "flags": recorded,
                "score": float(artifact.arrays["score"][index]),
                "predicted": bool(artifact.arrays["predicted"][index]),
            }
            for index, key, recorded in zip(indices, keys, flags, strict=True)
        ],
    }

"""Serve fixed report assignments produced by the offline clustering job."""

import json
import os
import re
from collections import Counter, defaultdict
from dataclasses import replace
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy import Connection

from api import model_store
from api.services.query import Filters, fetch_rows, predicates, where_sql

UNASSIGNED = -1
INSUFFICIENT = -2
SPECIAL_LABELS = {"unassigned": UNASSIGNED, "insufficient": INSUFFICIENT}
ARTIFACT_DIR = Path(
    os.environ.get(
        "VAERS_SYMPTOM_CLUSTER_DIR",
        Path(__file__).resolve().parents[2] / "models" / "clusters",
    )
)
VERSION = re.compile(r"[0-9a-f]{16}")


@lru_cache(maxsize=4)
def _load(path: Path, mtime_ns: int) -> dict:
    with path.open() as source:
        return json.load(source)


def _published() -> str | None:
    """Bản quản trị viên công bố (models/clusters/PUBLISHED), không thì bản ghim/bản mới nhất."""
    root = ARTIFACT_DIR.parent
    return model_store.requested("clusters", root) or model_store.published("clusters", root)


def artifact(conn: Connection, version: str | None = None) -> dict:
    """Kết quả phân cụm đã công bố. Bác sĩ dùng bản này cho tới khi quản trị viên huấn luyện và công bố bản mới,
    kể cả khi kho đã nạp thêm dữ liệu (báo cáo ngoài mẫu đơn giản là không có cụm)."""
    name = version or _published()
    if not name:
        raise HTTPException(503, "Chưa có mô hình phân cụm.")
    if not VERSION.fullmatch(name):
        raise HTTPException(422, "Phiên bản phân cụm không hợp lệ.")
    try:
        path = (ARTIFACT_DIR / f"{name}.json").resolve(strict=True)
        return _load(path, path.stat().st_mtime_ns)
    except FileNotFoundError:
        raise HTTPException(404 if version else 503, "Chưa có mô hình phân cụm.") from None


def cluster_key(version: str, number: int) -> str:
    suffix = {UNASSIGNED: "unassigned", INSUFFICIENT: "insufficient"}.get(number, str(number))
    return f"{version}-{suffix}"


def cluster_report_keys(conn: Connection, cluster_id: str) -> list[int]:
    version, suffix = cluster_id.split("-", 1)
    model = artifact(conn, version)
    number = SPECIAL_LABELS[suffix] if suffix in SPECIAL_LABELS else int(suffix)
    keys = [row[0] for row in model["assignments"] if row[1] == number]
    if not keys:
        raise HTTPException(404, "Không tìm thấy cụm triệu chứng.")
    return keys


def _terms(
    conn: Connection, keys: list[int], numbers: list[int], counts: Counter, feature_terms: list[str]
) -> dict:
    if not keys:
        return {}
    rows = fetch_rows(
        conn,
        """
        select s.symptom as term, selected.cluster, count(*) as reports
        from unnest(cast(:keys as bigint[]), cast(:clusters as int[])) as selected(report_key, cluster)
        join analytics.mart_report_symptom s using (report_key)
        where s.symptom = any(:terms)
        group by s.symptom, selected.cluster
    """,
        {"keys": keys, "clusters": numbers, "terms": feature_terms},
    )
    totals = Counter()
    by_cluster = defaultdict(list)
    for row in rows:
        totals[row["term"]] += row["reports"]
        by_cluster[row["cluster"]].append(row)

    result = {}
    for number, terms in by_cluster.items():
        # Prefer common and enriched terms, with a minimum report count to limit rare outliers.
        minimum = min(counts[number], max(3, (counts[number] + 19) // 20))
        ranked = sorted(
            (row for row in terms if row["reports"] >= minimum),
            key=lambda row: (
                -row["reports"] ** 2 / totals[row["term"]],
                -row["reports"],
                row["term"],
            ),
        )
        result[number] = [{**row, "sample_reports": totals[row["term"]]} for row in ranked[:8]]
    return result


def _detail(conn: Connection, focus: str, keys: list[int]) -> dict:
    groups = fetch_rows(
        conn,
        """
        select age_group as label, count(*) as reports from analytics.mart_report
        where report_key = any(:keys) group by age_group order by reports desc, label
    """,
        {"keys": keys},
    )
    manufacturers = fetch_rows(
        conn,
        """
        select coalesce(manufacturer, 'UNKNOWN') as label, count(distinct report_key) as reports
        from analytics.mart_report_vaccine where report_key = any(:keys)
        group by 1 order by reports desc, label limit 12
    """,
        {"keys": keys},
    )
    return {"id": focus, "age_groups": groups, "manufacturers": manufacturers}


def summarize(conn: Connection, f: Filters, focus: str | None, version: str | None = None) -> dict:
    model = artifact(conn, version)
    version = model["version"]
    meta = model["sample"]
    start, end = date.fromisoformat(meta["start"]), date.fromisoformat(meta["end"])
    current_start, current_end = f.recv_from or start, f.recv_to or end
    previous_end = current_start - timedelta(days=1) if start < current_start <= end else None
    previous_start = (
        previous_end - (current_end - current_start)
        if previous_end and current_start <= current_end <= end
        else None
    )
    if previous_start and previous_start < start:
        previous_start = None
    data_start = max(start, previous_start or current_start)
    data_end = min(end, current_end)
    assignments = {row[0]: row[1:] for row in model["assignments"]}
    clauses, params = predicates(
        replace(f, recv_from=data_start, recv_to=data_end),
        "r",
        symptom_filters_cohort=True,
    )
    clauses.append("r.report_key = any(:sample_keys)")
    rows = (
        fetch_rows(
            conn,
            f"""
        select r.report_key, r.recvdate from analytics.mart_report r{where_sql(clauses)}
    """,
            {**params, "sample_keys": list(assignments)},
        )
        if data_start <= data_end
        else []
    )

    current = {row["report_key"] for row in rows if row["recvdate"] >= current_start}
    previous = {row["report_key"] for row in rows if row["recvdate"] < current_start}
    current_keys = list(current)
    numbers = [assignments[key][0] for key in current_keys]
    counts = Counter(numbers)
    earlier = Counter(assignments[key][0] for key in previous)
    all_terms = _terms(conn, current_keys, numbers, counts, model["feature_terms"])
    cluster_numbers = sorted(
        counts.keys() | earlier.keys(), key=lambda number: (number < 0, -counts[number], number)
    )
    clusters = [
        {
            "id": cluster_key(version, number),
            "number": number,
            "reports": counts[number],
            "previous_reports": earlier[number] if previous_start else None,
            "terms": all_terms.get(number, []),
        }
        for number in cluster_numbers
    ]

    detail = None
    if focus:
        matched = [item for item in clusters if item["id"] == focus and item["reports"] > 0]
        if matched:
            detail = _detail(
                conn, focus, [key for key in current if assignments[key][0] == matched[0]["number"]]
            )

    # Retain small groups in the visualization and bound the browser payload.
    by_cluster = Counter()
    points = []
    for key, (number, x, y, _) in assignments.items():
        if key in current and x is not None and by_cluster[number] < 100:
            by_cluster[number] += 1
            points.append({"number": number, "x": x, "y": y})
    return {
        "version": version,
        "representation": model["config"]["candidate"],
        "population": meta["population"],
        "pilot": {"start": start, "end": end, "reports": len(assignments)},
        "current": {"start": current_start, "end": current_end, "reports": len(current)},
        "previous": (
            {"start": previous_start, "end": previous_end, "reports": len(previous)}
            if previous_start
            else None
        ),
        "clusters": clusters,
        "points": points,
        "detail": detail,
    }

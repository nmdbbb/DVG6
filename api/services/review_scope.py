from dataclasses import replace
from typing import Annotated

from fastapi import Depends, HTTPException, Query
from sqlalchemy import Connection

from api.schemas.review import OnsetBand, ReviewScope, Term
from api.services import uc8
from api.services.query import Filters, get_filters, predicates
from api.services.symptom_clusters import cluster_report_keys

ONSET_BANDS = {
    "0": (0, 0),
    "1": (1, 1),
    "2": (2, 2),
    "3-4": (3, 4),
    "5-7": (5, 7),
    "8-14": (8, 14),
    "15-30": (15, 30),
    "31+": (31, None),
}


def detail_predicates(
    f: Filters,
    co_symptom: str | None = None,
    onset_band: OnsetBand | None = None,
    *,
    uc8_scope: bool = False,
) -> tuple[list[str], dict]:
    filters = replace(f, severity=None) if uc8_scope else f
    clauses, params = predicates(filters, "r", symptom_filters_cohort=True)
    if co_symptom:
        if not f.symptom or f.symptom == co_symptom:
            raise HTTPException(422, "Cần hai biến cố khác nhau để lọc đồng báo cáo.")
        clauses.append(
            """exists (select 1 from analytics.mart_report_symptom paired
                       where paired.report_key = r.report_key and paired.symptom = :co_symptom)"""
        )
        params["co_symptom"] = co_symptom
    if onset_band:
        low, high = ONSET_BANDS[onset_band]
        clauses.append("r.numdays >= :onset_low")
        params["onset_low"] = low
        if high is not None:
            clauses.append("r.numdays <= :onset_high")
            params["onset_high"] = high
    return clauses, params


def restrict_to_cluster(
    conn: Connection, clauses: list[str], params: dict, cluster_id: str | None
) -> None:
    if cluster_id:
        clauses.append("r.report_key = any(:cluster_keys)")
        params["cluster_keys"] = cluster_report_keys(conn, cluster_id)


def saved_scope_predicates(conn: Connection, scope: ReviewScope) -> tuple[list[str], dict]:
    filters = Filters(
        **scope.model_dump(exclude={"co_symptom", "onset_band", "cluster_id", "uc8_version"})
    )
    clauses, params = detail_predicates(
        filters, scope.co_symptom, scope.onset_band, uc8_scope=bool(scope.uc8_version)
    )
    restrict_to_cluster(conn, clauses, params, scope.cluster_id)
    if scope.uc8_version:
        restrict_to_uc8(uc8.load(conn, scope.uc8_version), filters, clauses, params)
    return clauses, params


def restrict_to_uc8(
    snapshot: uc8.UC8Snapshot, f: Filters, clauses: list[str], params: dict
) -> None:
    clauses.append("r.report_key = any(:uc8_serious_keys)")
    params["uc8_serious_keys"] = snapshot.serious_keys(f)


def get_report_detail(
    f: Annotated[Filters, Depends(get_filters)],
    co_symptom: Annotated[Term | None, Query()] = None,
    onset_band: OnsetBand | None = None,
) -> tuple[str | None, OnsetBand | None]:
    if co_symptom and (not f.symptom or f.symptom == co_symptom):
        raise HTTPException(422, "Cần hai biến cố khác nhau để lọc đồng báo cáo.")
    return co_symptom, onset_band

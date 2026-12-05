"""Read-only VAERS surveillance of deduplicated reports."""

from dataclasses import replace
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response
from sqlalchemy import Connection, text

from api.deps import get_conn, require_role
from api.routers.explore import _periods as resolve_periods
from api.schemas.common import Envelope, envelope
from api.schemas.review import OnsetBand
from api.schemas.surveillance import GroupBy, GroupCount, ReportDetail, ReportPage, Surveillance
from api.services.query import (
    OUTCOME_COLUMN,
    REPORT_TRAITS,
    Filters,
    fetch_rows,
    get_filters,
    latest_as_of,
    predicates,
    run_cached,
    vaccine_clauses,
    vaccine_relation,
    where_sql,
)
from api.services.review_scope import detail_predicates, get_report_detail

router = APIRouter(
    prefix="/surveillance",
    tags=["surveillance"],
    dependencies=[Depends(require_role("doctor", "admin"))],
)

MART = "analytics.mart_report"
SERIOUS = "(r.hospital or r.life_threatening or r.disabled or r.died)"
VACCINE_GROUPS = ("manufacturer", "product", "vaccine_type", "dose_series", "lot")
GROUP_COLUMNS = {
    "age_group": "r.age_group",
    "sex": "r.sex",
    "state_code": "t.state_code",
    **{key: f"v.{key}" for key in VACCINE_GROUPS},
}


def _periods(conn: Connection, f: Filters) -> dict | None:
    if any(day is not None and not 1900 <= day.year <= 2100 for day in (f.recv_from, f.recv_to)):
        raise HTTPException(422, "Ngày nhận báo cáo phải nằm trong khoảng 1900–2100.")
    return resolve_periods(conn, f)


def _scope(f: Filters, per: dict) -> Filters:
    return replace(f, recv_from=per["cur_from"], recv_to=per["cur_to"])


def _range(f: Filters) -> dict:
    return {"start": f.recv_from, "end": f.recv_to}


def _weekly(conn: Connection, f: Filters) -> tuple[list[dict], int, list[dict]]:
    clauses, params = predicates(f, "r", symptom_filters_cohort=True)
    columns = ", ".join(
        f"count(*) filter (where r.{column}) as {outcome}"
        for outcome, column in OUTCOME_COLUMN.items()
    )
    rows = fetch_rows(
        conn,
        f"""
        select date_trunc('week', r.recvdate)::date as week, count(*) as reports,
               count(*) filter (where {SERIOUS}) as serious, {columns}
        from {MART} r{where_sql(clauses)}
        group by 1 order by 1
        """,
        params,
    )
    indexed = {r["week"]: r["reports"] for r in rows}
    monday = f.recv_from - timedelta(days=f.recv_from.weekday())
    weeks = []
    while monday <= f.recv_to:
        weeks.append(
            {
                "start": max(monday, f.recv_from),
                "end": min(monday + timedelta(days=6), f.recv_to),
                "reports": indexed.get(monday, 0),
            }
        )
        monday += timedelta(days=7)
    serious = sum(r["serious"] for r in rows)
    outcomes = [
        {"outcome": outcome, "reports": sum(r[outcome] for r in rows)} for outcome in OUTCOME_COLUMN
    ]
    return weeks, serious, outcomes


def _frequency(conn: Connection, f: Filters, previous: Filters | None) -> list[dict]:
    clauses, params = predicates(f, "s")
    if f.symptom:
        clauses.append("s.symptom = :selected_symptom")
        params["selected_symptom"] = f.symptom
    current = fetch_rows(
        conn,
        f"""
        select s.symptom, count(*) as current
        from analytics.mart_report_symptom s{where_sql(clauses)}
        group by 1 order by 2 desc, 1 limit 10
        """,
        params,
    )
    # Include a selected term even when the current count is zero.
    if not current and f.symptom:
        current = [{"symptom": f.symptom, "current": 0}]
    counts = {}
    if previous and current:
        clauses, params = predicates(previous, "s")
        clauses.append("s.symptom = any(:terms)")
        params["terms"] = [r["symptom"] for r in current]
        counts = dict(
            conn.execute(
                text(
                    f"""
            select s.symptom, count(*)
            from analytics.mart_report_symptom s{where_sql(clauses)}
            group by 1
        """
                ),
                params,
            ).all()
        )
    return [{**r, "previous": counts.get(r["symptom"], 0) if previous else None} for r in current]


def _dashboard(conn: Connection, f: Filters) -> dict:
    per = _periods(conn, f)
    if not per:
        return dict(
            current=_range(f),
            previous=None,
            data_min=None,
            data_max=None,
            reports=0,
            previous_reports=None,
            serious=0,
            weeks=[],
            frequency=[],
            outcomes=[],
        )
    f = _scope(f, per)
    previous = None
    previous_reports = None
    if per["dmin"] <= per["prev_from"] and per["cur_to"] <= per["dmax"]:
        previous = replace(f, recv_from=per["prev_from"], recv_to=per["prev_to"])
        clauses, params = predicates(previous, "r", symptom_filters_cohort=True)
        previous_reports = conn.execute(
            text(f"select count(*) from {MART} r{where_sql(clauses)}"), params
        ).scalar_one()
    weeks, serious, outcomes = _weekly(conn, f)
    return dict(
        current=_range(f),
        previous=_range(previous) if previous else None,
        data_min=per["dmin"],
        data_max=per["dmax"],
        reports=sum(w["reports"] for w in weeks),
        previous_reports=previous_reports,
        serious=serious,
        weeks=weeks,
        frequency=_frequency(conn, f, previous),
        outcomes=outcomes,
    )


@router.get("/overview", response_model=Envelope[Surveillance])
def overview(f: Filters = Depends(get_filters), conn: Connection = Depends(get_conn)):
    conn.execute(text("set local max_parallel_workers_per_gather = 0"))
    rows, as_of = run_cached(conn, "surveillance-overview", f, {}, lambda: _dashboard(conn, f))
    return envelope(rows, MART, as_of)


def _groups(conn: Connection, f: Filters, group_by: GroupBy) -> list[dict]:
    per = _periods(conn, f)
    if not per:
        return []
    base = _scope(replace(f, symptom=None), per)
    clauses, params = predicates(base, "r")
    membership = "true"
    if f.symptom:
        membership = """exists (
            select 1 from analytics.mart_report_symptom sy
            where sy.report_key = r.report_key and sy.symptom = :selected_symptom
        )"""
        params["selected_symptom"] = f.symptom
    join = ""
    if group_by in VACCINE_GROUPS:
        join = f"join {vaccine_relation(base, group_by)} v on v.report_key = r.report_key"
        vaccine, bound = vaccine_clauses(base, "v")
        clauses.extend(vaccine)
        params.update(bound)
    elif group_by == "state_code":
        join = f"join {REPORT_TRAITS} t on t.report_key = r.report_key"
    limit = 60 if group_by == "state_code" else 20
    return fetch_rows(
        conn,
        f"""
        select {GROUP_COLUMNS[group_by]} as value,
               count(distinct r.report_key) filter (where {membership}) as reports,
               count(distinct r.report_key) as denominator
        from {MART} r {join}{where_sql(clauses)}
        group by 1 order by 2 desc, 1 limit {limit}
    """,
        params,
    )


@router.get("/groups", response_model=Envelope[list[GroupCount]])
def groups(
    group_by: GroupBy = "age_group",
    f: Filters = Depends(get_filters),
    conn: Connection = Depends(get_conn),
):
    conn.execute(text("set local max_parallel_workers_per_gather = 0"))
    data, as_of = run_cached(
        conn, "surveillance-groups", f, {"group_by": group_by}, lambda: _groups(conn, f, group_by)
    )
    return envelope(data, MART, as_of)


@router.get("/reports", response_model=Envelope[ReportPage])
def reports(
    page: int = Query(1, ge=1, le=100_000),
    f: Filters = Depends(get_filters),
    detail: tuple[str | None, OnsetBand | None] = Depends(get_report_detail),
    conn: Connection = Depends(get_conn),
):
    conn.execute(text("set transaction isolation level repeatable read, read only"))
    conn.execute(text("set local max_parallel_workers_per_gather = 0"))
    as_of = latest_as_of(conn)
    per = _periods(conn, f)
    if not per:
        return envelope(dict(current=_range(f), total=0, rows=[]), MART, as_of)
    f = _scope(f, per)
    clauses, params = detail_predicates(f, *detail)
    scope = where_sql(clauses)
    total = conn.execute(text(f"select count(*) from {MART} r{scope}"), params).scalar_one()
    flag_values = ", ".join(
        f"case when r.{column} then '{outcome}' end" for outcome, column in OUTCOME_COLUMN.items()
    )
    rows = fetch_rows(
        conn,
        f"""
        with selected as materialized (
            select r.report_key, r.recvdate, r.age_group, r.sex, r.age_yrs, r.numdays,
                   array_remove(array[{flag_values}], null) as outcomes
            from {MART} r{scope}
            order by r.recvdate desc, r.report_key desc limit 25 offset :skip
        )
        select r.*,
               array(select sy.symptom from analytics.mart_report_symptom sy
                     where sy.report_key = r.report_key order by sy.symptom) as symptoms,
               array(select distinct v.product from analytics.mart_report_vaccine v
                     where v.report_key = r.report_key order by v.product) as vaccines
        from selected r order by r.recvdate desc, r.report_key desc
    """,
        {**params, "skip": (page - 1) * 25},
    )
    return envelope(dict(current=_range(f), total=total, rows=rows), MART, as_of)


@router.get("/reports/{report_key}", response_model=Envelope[ReportDetail])
def report_detail(
    response: Response,
    report_key: int = Path(ge=1, le=2**53 - 1),
    conn: Connection = Depends(get_conn),
):
    source = "analytics.mart_report_detail"
    conn.execute(text("set local max_parallel_workers_per_gather = 0"))
    if not conn.execute(text("select to_regclass(:name)"), {"name": source}).scalar():
        raise HTTPException(503, "Chi tiết nguồn VAERS chưa được nạp vào kho.")
    row = (
        conn.execute(
            text(
                f"""
            select report_key, source_id, vax_date, onset_date, hospdays, narrative,
                   lab_data, recovery_code, has_source_report, vaccines
            from {source} where report_key = :key
        """
            ),
            {"key": report_key},
        )
        .mappings()
        .first()
    )
    if row is None:
        raise HTTPException(404, "Không tìm thấy mã báo cáo trong kho VAERS hiện hành.")
    response.headers["Cache-Control"] = "private, no-store"
    return envelope(dict(row), source, latest_as_of(conn))

"""Read-only VAERS surveillance of deduplicated reports."""

from calendar import monthrange
from dataclasses import replace
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response
from sqlalchemy import Connection, text

from api.deps import get_conn, require_role
from api.routers.explore import _periods as resolve_periods
from api.schemas.common import Envelope, envelope
from api.schemas.review import OnsetBand
from api.schemas.surveillance import (
    ComparisonGroup,
    GroupBy,
    GroupCount,
    OverviewComparison,
    ReportDetail,
    ReportPage,
    Surveillance,
)
from api.schemas.symptom_clusters import (
    ClusterId,
    ClusterPrediction,
    ClusterPredictionRequest,
    SymptomClusterPage,
)
from api.schemas.uc8 import (
    UC8ContributorPage,
    UC8Feature,
    UC8LiveSummary,
    UC8ModelInfo,
    UC8Monitoring,
    UC8Overview,
    UC8Prediction,
    UC8PredictionRequest,
    UC8Version,
)
from api.services import uc8, uc8_monitor
from api.services.cluster_prediction import predict_cluster
from api.services.query import (
    OUTCOME_COLUMN,
    REPORT_TRAITS,
    Filters,
    fetch_rows,
    get_filters,
    latest_as_of,
    predicates,
    run_cached,
    serious_flag,
    vaccine_clauses,
    vaccine_relation,
    where_sql,
)
from api.services.review_scope import (
    detail_predicates,
    get_report_detail,
    restrict_to_cluster,
    restrict_to_uc8,
)
from api.services.symptom_clusters import summarize
from api.services.uc8_prediction import live_summary, model_info, predict_uc8

router = APIRouter(
    prefix="/surveillance",
    tags=["surveillance"],
    dependencies=[Depends(require_role("doctor", "admin"))],
)

MART = "analytics.mart_report"
SERIOUS = serious_flag("r")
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


def _previous_scope(f: Filters, per: dict) -> Filters | None:
    if per["dmin"] <= per["prev_from"] and per["cur_to"] <= per["dmax"]:
        return replace(f, recv_from=per["prev_from"], recv_to=per["prev_to"])
    return None


def _bucket_rows(f: Filters, per: dict, indexed: dict, *, monthly: bool) -> list[dict]:
    start = f.recv_from
    cursor = start.replace(day=1) if monthly else start - timedelta(days=start.weekday())
    buckets = []
    while cursor <= f.recv_to:
        length = monthrange(cursor.year, cursor.month)[1] if monthly else 7
        last = cursor + timedelta(days=length - 1)
        lower = max(start, cursor)
        upper = min(last, f.recv_to)
        covered = lower <= per["dmax"] and upper >= per["dmin"]
        buckets.append(
            {
                "start": lower,
                "end": upper,
                "reports": indexed.get(cursor, 0) if covered else None,
                "partial": lower > cursor
                or upper < last
                or lower < per["dmin"]
                or upper > per["dmax"],
            }
        )
        cursor = last + timedelta(days=1)
    return buckets


def _trend_and_counts(conn: Connection, f: Filters, per: dict) -> dict:
    clauses, params = predicates(f, "r", symptom_filters_cohort=True)
    columns = ", ".join(
        f"count(*) filter (where r.{column}) as {outcome}"
        for outcome, column in OUTCOME_COLUMN.items()
    )
    rows = fetch_rows(
        conn,
        f"""
        with grouped as (
            select date_trunc('week', r.recvdate)::date as week,
                   r.recv_month::date as month, count(*) as reports,
                   count(*) filter (where {SERIOUS}) as serious, {columns}
            from {MART} r{where_sql(clauses)}
            group by grouping sets ((date_trunc('week', r.recvdate)::date), (r.recv_month::date))
        )
        select * from grouped
    """,
        params,
    )
    weeks = {row["week"]: row["reports"] for row in rows if row["week"] is not None}
    months = {row["month"]: row["reports"] for row in rows if row["month"] is not None}
    totals = [row for row in rows if row["week"] is not None]
    return {
        "weeks": _bucket_rows(f, per, weeks, monthly=False),
        "months": _bucket_rows(f, per, months, monthly=True),
        "reports": sum(weeks.values()),
        "serious": sum(row["serious"] for row in totals),
        "outcomes": [
            {"outcome": name, "reports": sum(row[name] for row in totals)}
            for name in OUTCOME_COLUMN
        ],
    }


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
            previous_serious=None,
            serious=0,
            weeks=[],
            months=[],
            frequency=[],
            outcomes=[],
        )
    f = _scope(f, per)
    previous = _previous_scope(f, per)
    previous_counts = None
    if previous:
        clauses, params = predicates(previous, "r", symptom_filters_cohort=True)
        previous_counts = (
            conn.execute(
                text(
                    f"""
            select count(*) as reports, count(*) filter (where {SERIOUS}) as serious
            from {MART} r{where_sql(clauses)}
        """
                ),
                params,
            )
            .mappings()
            .one()
        )
    return {
        "current": _range(f),
        "previous": _range(previous) if previous else None,
        "data_min": per["dmin"],
        "data_max": per["dmax"],
        "previous_reports": previous_counts["reports"] if previous_counts else None,
        "previous_serious": previous_counts["serious"] if previous_counts else None,
        "frequency": _frequency(conn, f, previous),
        **_trend_and_counts(conn, f, per),
    }


@router.get("/overview", response_model=Envelope[Surveillance])
def overview(f: Filters = Depends(get_filters), conn: Connection = Depends(get_conn)):
    conn.execute(text("set transaction isolation level repeatable read, read only"))
    conn.execute(text("set local max_parallel_workers_per_gather = 0"))
    rows, as_of = run_cached(conn, "surveillance-overview", f, {}, lambda: _dashboard(conn, f))
    return envelope(rows, MART, as_of)


def _compare(conn: Connection, f: Filters, group_by: ComparisonGroup) -> dict:
    per = _periods(conn, f)
    if not per:
        return {"current": _range(f), "previous": None, "groups": []}
    f = _scope(f, per)
    previous = _previous_scope(f, per)
    if not previous:
        return {"current": _range(f), "previous": None, "groups": []}
    paired = replace(f, recv_from=previous.recv_from)
    clauses, params = predicates(paired, "r", symptom_filters_cohort=True)
    params["split"] = f.recv_from
    rows = fetch_rows(
        conn,
        f"""
        select {GROUP_COLUMNS[group_by]} as value,
               count(*) filter (where r.recvdate >= :split) as current_reports,
               count(*) filter (where r.recvdate < :split) as previous_reports,
               count(*) filter (where r.recvdate >= :split and {SERIOUS}) as current_serious,
               count(*) filter (where r.recvdate < :split and {SERIOUS}) as previous_serious
        from {MART} r{where_sql(clauses)}
        group by 1 order by 1
    """,
        params,
    )
    return {"current": _range(f), "previous": _range(previous), "groups": rows}


@router.get("/overview/changes", response_model=Envelope[OverviewComparison])
def overview_changes(
    group_by: ComparisonGroup = "age_group",
    f: Filters = Depends(get_filters),
    conn: Connection = Depends(get_conn),
):
    conn.execute(text("set transaction isolation level repeatable read, read only"))
    conn.execute(text("set local max_parallel_workers_per_gather = 0"))
    data, as_of = run_cached(
        conn,
        "surveillance-overview-changes",
        f,
        {"group_by": group_by},
        lambda: _compare(conn, f, group_by),
    )
    return envelope(data, MART, as_of)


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


@router.get("/symptom-clusters", response_model=Envelope[SymptomClusterPage])
def symptom_clusters(
    focus: ClusterId | None = None,
    f: Filters = Depends(get_filters),
    conn: Connection = Depends(get_conn),
):
    conn.execute(text("set transaction isolation level repeatable read, read only"))
    conn.execute(text("set local max_parallel_workers_per_gather = 0"))
    return envelope(summarize(conn, f, focus), "analytics.mart_report_symptom", latest_as_of(conn))


@router.post("/symptom-clusters/predict", response_model=Envelope[ClusterPrediction])
def assign_symptom_cluster(body: ClusterPredictionRequest, conn: Connection = Depends(get_conn)):
    prediction = predict_cluster(conn, body)
    return envelope(prediction, "Mô hình phân cụm triệu chứng VAERS")


@router.get("/uc8", response_model=Envelope[UC8Overview])
def uc8_overview(f: Filters = Depends(get_filters), conn: Connection = Depends(get_conn)):
    conn.execute(text("set transaction isolation level repeatable read, read only"))
    conn.execute(text("set local max_parallel_workers_per_gather = 0"))
    snapshot = uc8.load(conn)
    data, as_of = run_cached(
        conn,
        "surveillance-uc8",
        f,
        {"version": snapshot.metadata["version"]},
        lambda: uc8.summarize(conn, snapshot, f),
    )
    return envelope(data, "UC8 · VAERS", as_of)


@router.get("/uc8/model", response_model=Envelope[UC8ModelInfo])
def uc8_model(conn: Connection = Depends(get_conn)):
    """Hệ số của mô hình đang nạp ở worker (gói đã kiểm định nếu có, không thì tệp trọng số mặc định)."""
    return envelope(model_info(conn), "UC8 · Logistic Regression")


@router.get("/uc8/live", response_model=Envelope[UC8LiveSummary])
def uc8_live(f: Filters = Depends(get_filters), conn: Connection = Depends(get_conn)):
    """Áp mô hình đang nạp lên báo cáo COVID-19 trong kỳ và bộ lọc đang xem."""
    conn.execute(text("set transaction isolation level repeatable read, read only"))
    data, as_of = run_cached(conn, "surveillance-uc8-live", f, {}, lambda: live_summary(conn, f))
    return envelope(data, "UC8 · Logistic Regression · VAERS", as_of)


@router.post("/uc8/predict", response_model=Envelope[UC8Prediction])
def predict_serious_flag(body: UC8PredictionRequest, conn: Connection = Depends(get_conn)):
    prediction = predict_uc8(conn, body)
    return envelope(prediction, "UC8 · Logistic Regression · VAERS")


@router.get("/uc8/monitoring", response_model=Envelope[UC8Monitoring])
def uc8_monitoring(f: Filters = Depends(get_filters), conn: Connection = Depends(get_conn)):
    conn.execute(text("set transaction isolation level repeatable read, read only"))
    conn.execute(text("set local max_parallel_workers_per_gather = 0"))
    snapshot = uc8.load(conn)
    data, as_of = run_cached(
        conn,
        "surveillance-uc8-monitoring",
        f,
        {"version": snapshot.metadata["version"]},
        lambda: uc8_monitor.summarize_monitor(conn, snapshot, f),
    )
    return envelope(data, "UC8 · VAERS", as_of)


@router.get("/uc8/monitoring/contributors", response_model=Envelope[UC8ContributorPage])
def uc8_monitoring_contributors(
    version: UC8Version,
    feature: UC8Feature,
    value: str = Query(max_length=100),
    page: int = Query(1, ge=1, le=100_000),
    f: Filters = Depends(get_filters),
    conn: Connection = Depends(get_conn),
):
    conn.execute(text("set transaction isolation level repeatable read, read only"))
    snapshot = uc8.load(conn, version)
    return envelope(
        uc8_monitor.contributors(conn, snapshot, f, feature, value, page),
        "UC8 · VAERS",
        latest_as_of(conn),
    )


@router.get("/reports", response_model=Envelope[ReportPage])
def reports(
    page: int = Query(1, ge=1, le=100_000),
    f: Filters = Depends(get_filters),
    detail: tuple[str | None, OnsetBand | None] = Depends(get_report_detail),
    cluster_id: ClusterId | None = None,
    uc8_version: UC8Version | None = None,
    conn: Connection = Depends(get_conn),
):
    conn.execute(text("set transaction isolation level repeatable read, read only"))
    conn.execute(text("set local max_parallel_workers_per_gather = 0"))
    as_of = latest_as_of(conn)
    per = _periods(conn, f)
    if not per:
        return envelope(dict(current=_range(f), total=0, rows=[]), MART, as_of)
    f = _scope(f, per)
    if cluster_id and uc8_version:
        raise HTTPException(422, "Chọn phạm vi từ một nguồn rà soát.")
    snapshot = uc8.load(conn, uc8_version) if uc8_version else None
    clauses, params = detail_predicates(f, *detail, uc8_scope=snapshot is not None)
    restrict_to_cluster(conn, clauses, params, cluster_id)
    if snapshot:
        restrict_to_uc8(snapshot, f, clauses, params)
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
    if snapshot:
        for row, flags in zip(
            rows, snapshot.flags_for([item["report_key"] for item in rows]), strict=True
        ):
            row["uc8_flags"] = flags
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

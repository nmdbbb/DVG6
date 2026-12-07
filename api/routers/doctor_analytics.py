"""Clinical dashboard aggregates using the same report cohort as the drill-down."""

from dataclasses import replace

from fastapi import APIRouter, Depends, Query
from sqlalchemy import Connection, text

from api.deps import get_conn, require_role
from api.routers.surveillance import MART, _periods, _range, _scope
from api.schemas.common import Envelope, envelope
from api.schemas.doctor_analytics import ClinicalProfile, Dimension, MatrixCell
from api.schemas.explore import DimensionValue
from api.services.query import (
    REPORT_TRAITS,
    VACCINE_TRAITS,
    Filters,
    fetch_rows,
    get_filters,
    predicates,
    run_cached,
    serious_flag,
    vaccine_clauses,
    vaccine_relation,
    where_sql,
)

router = APIRouter(
    prefix="/surveillance",
    tags=["surveillance"],
    dependencies=[Depends(require_role("doctor", "admin"))],
)
DIMENSION_LABEL = {
    "state_code": REPORT_TRAITS,
    "vaccine_type": VACCINE_TRAITS,
    "dose_series": VACCINE_TRAITS,
    "lot": VACCINE_TRAITS,
}
MISSING_LABELS = ("age", "sex", "state", "onset", "recovery", "lot", "lab", "narrative")


def _serial(conn: Connection) -> None:
    conn.execute(text("set local max_parallel_workers_per_gather = 0"))


@router.get("/filter-options/{dimension}", response_model=Envelope[list[DimensionValue]])
def filter_options(
    dimension: Dimension,
    q: str | None = Query(None, max_length=100),
    conn: Connection = Depends(get_conn),
):
    _serial(conn)
    relation = DIMENSION_LABEL[dimension]
    data, as_of = run_cached(
        conn,
        "surveillance-filter-options",
        Filters(),
        {"dimension": dimension, "q": q},
        lambda: fetch_rows(
            conn,
            f"""
            select {dimension} as value, {dimension} as label,
                   count(distinct report_key) as n_reports
            from {relation}
            where cast(:q as text) is null or strpos(lower({dimension}), lower(:q)) > 0
            group by 1 order by n_reports desc, 1 limit 40
        """,
            {"q": q},
        ),
    )
    return envelope(data, relation, as_of)


def _profile(conn: Connection, f: Filters) -> dict:
    periods = _periods(conn, f)
    if not periods:
        return dict(period=_range(f), reports=0, median_onset=None, strata=[], missing=[])
    f = _scope(f, periods)
    clauses, params = predicates(f, "r", symptom_filters_cohort=True)
    rows = fetch_rows(
        conn,
        f"""
        with cohort as materialized (
            select r.report_key, r.age_yrs, r.sex, r.numdays, r.hospital, r.died,
                   case when {serious_flag('r')} then 'serious' else 'other' end as severity
            from {MART} r{where_sql(clauses)}
        ), with_lot as (
            select distinct v.report_key
            from {VACCINE_TRAITS} v join cohort r on r.report_key = v.report_key
            where v.lot <> 'UNKNOWN'
        )
        select r.severity, count(*) as reports,
               count(*) filter (where t.recovery = 'Y') as recovered,
               count(*) filter (where t.recovery = 'N') as not_recovered,
               count(*) filter (where coalesce(t.recovery, 'UNKNOWN') = 'UNKNOWN') as recovery_unknown,
               count(*) filter (where r.hospital) as hospitalized,
               count(*) filter (where r.died) as death,
               count(*) filter (where r.age_yrs is null) as age,
               count(*) filter (where r.sex not in ('F','M')) as sex,
               count(*) filter (where coalesce(t.state_code,'UNKNOWN') = 'UNKNOWN') as state,
               count(*) filter (where r.numdays is null or r.numdays < 0) as onset,
               count(*) filter (where l.report_key is null) as lot,
               count(*) filter (where t.has_lab is not true) as lab,
               count(*) filter (where t.has_narrative is not true) as narrative,
               (select percentile_cont(0.5) within group (order by numdays)
                from cohort where numdays >= 0) as median_onset
        from cohort r left join {REPORT_TRAITS} t using (report_key)
        left join with_lot l using (report_key)
        group by 1 order by 1
    """,
        params,
    )
    missing = [
        {
            "field": label,
            "missing": sum(
                row["recovery_unknown" if label == "recovery" else label] for row in rows
            ),
        }
        for label in MISSING_LABELS
    ]
    return dict(
        period=_range(f),
        reports=sum(row["reports"] for row in rows),
        median_onset=rows[0]["median_onset"] if rows else None,
        strata=rows,
        missing=missing,
    )


@router.get("/clinical-profile", response_model=Envelope[ClinicalProfile])
def clinical_profile(f: Filters = Depends(get_filters), conn: Connection = Depends(get_conn)):
    _serial(conn)
    data, as_of = run_cached(
        conn, "surveillance-clinical-profile", f, {}, lambda: _profile(conn, f)
    )
    return envelope(data, MART, as_of)


def _matrix(conn: Connection, f: Filters) -> list[dict]:
    periods = _periods(conn, f)
    if not periods:
        return []
    base = _scope(replace(f, symptom=None), periods)
    clauses, params = predicates(base, "r")
    vaccine, bound = vaccine_clauses(base, "v")
    params.update(bound)
    if f.symptom:
        params["matrix_symptom"] = f.symptom
    terms = (
        """select cast(:matrix_symptom as text) as symptom"""
        if f.symptom
        else """
        select s.symptom from analytics.mart_report_symptom s join cohort r using(report_key)
        group by 1 order by count(*) desc, 1 limit 8
    """
    )
    return fetch_rows(
        conn,
        f"""
        with cohort as materialized (
            select r.report_key from {MART} r{where_sql(clauses)}
        ), membership as materialized (
            select distinct v.product, r.report_key
            from cohort r join {vaccine_relation(base)} v using (report_key)
            {where_sql(vaccine)}
        ), products as (
            select product, count(*) as denominator from membership
            group by 1 order by 2 desc, 1 limit 8
        ), terms as ({terms}), counts as (
            select m.product, s.symptom, count(distinct m.report_key) as reports
            from membership m join products p using(product)
            join analytics.mart_report_symptom s using(report_key) join terms t using(symptom)
            group by 1,2
        )
        select p.product, t.symptom, coalesce(c.reports,0) as reports, p.denominator
        from products p cross join terms t left join counts c using(product,symptom)
        order by p.denominator desc, p.product, t.symptom
    """,
        params,
    )


@router.get("/vaccine-matrix", response_model=Envelope[list[MatrixCell]])
def matrix(f: Filters = Depends(get_filters), conn: Connection = Depends(get_conn)):
    _serial(conn)
    data, as_of = run_cached(conn, "surveillance-vaccine-matrix", f, {}, lambda: _matrix(conn, f))
    return envelope(data, MART, as_of)

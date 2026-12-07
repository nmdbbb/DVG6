"""Matched-cohort versions of the six dashboard EDA notebook comparisons."""

from dataclasses import replace
from itertools import combinations
from math import log

from sqlalchemy import Connection

from api.schemas.eda import EdaGroup, EdaMeasure, EdaSection
from api.services.query import (
    OUTCOME_COLUMN,
    Filters,
    fetch_rows,
    predicates,
    vaccine_clauses,
    vaccine_relation,
    where_sql,
)

PERIODS = ("current", "previous")
MFR = ("PFIZER-BIONTECH", "MODERNA", "JANSSEN")
BANDS = ("0", "1", "2", "3–4", "5–7", "8–14", "15–30", "31+")
ONSET_CASE = """case when s.numdays <= 2 then s.numdays::text when s.numdays <= 4 then '3–4'
when s.numdays <= 7 then '5–7' when s.numdays <= 14 then '8–14'
when s.numdays <= 30 then '15–30' else '31+' end"""


def psi(reference: list[float], current: list[float]) -> float | None:
    if not any(reference) or not any(current):
        return None
    ref, cur = [[max(v, 1e-6) for v in seq] for seq in (reference, current)]
    a, b = sum(ref), sum(cur)
    return sum((y / b - x / a) * log((y / b) / (x / a)) for x, y in zip(ref, cur, strict=True))


def binary_psi(n0: int, d0: int, n1: int, d1: int) -> float | None:
    if min(d0, d1) == 0:
        return None
    p0, p1 = n0 / d0, n1 / d1
    return psi([p0, 1 - p0], [p1, 1 - p1])


class Cohorts:
    def __init__(self, conn: Connection, f: Filters, periods: dict, eda: str):
        self.conn = conn
        self.f = f
        self.has_reference = (
            periods["prev_from"] >= periods["dmin"] and periods["cur_to"] <= periods["dmax"]
        )
        scope = replace(
            f,
            recv_from=periods["prev_from"] if self.has_reference else periods["cur_from"],
            recv_to=periods["cur_to"],
        )
        filters, self.params = predicates(scope, "r", symptom_filters_cohort=eda == "A0")
        self.params["split"] = periods["cur_from"]
        self.sql = f"""
            with cohort as materialized (
                select r.*, case when r.recvdate < :split then 'previous' else 'current' end as period
                from analytics.mart_report r{where_sql(filters)}
            )
        """
        rows = self.query("select period, count(*) as n from cohort group by 1")
        self.totals = {p: next((r["n"] for r in rows if r["period"] == p), 0) for p in PERIODS}

    def query(self, query: str, params: dict | None = None) -> list[dict]:
        return fetch_rows(self.conn, self.sql + query, {**self.params, **(params or {})})

    def terms(self, *, onset: bool = False, include_pair: bool = False) -> list[str]:
        if self.f.symptom and not include_pair:
            return [self.f.symptom]
        valid = " and s.numdays >= 0" if onset else ""
        rows = self.query(
            f"""
            select s.symptom from cohort c join analytics.mart_report_symptom s using(report_key)
            where c.period = 'current'{valid}
            group by 1 order by count(distinct c.report_key) desc, 1 limit 10
        """
        )
        terms = [r["symptom"] for r in rows]
        if self.f.symptom and self.f.symptom not in terms:
            terms = [self.f.symptom, *terms[:9]]
        return terms

    def vaccine_members(self, key: str) -> tuple[str, dict]:
        conditions, params = vaccine_clauses(self.f, "v")
        return (
            f"""
            select distinct c.period, c.report_key, v.{key} as bucket
            from cohort c join {vaccine_relation(self.f, key)} v using (report_key)
            {where_sql(conditions)}
        """,
            params,
        )


def _index(rows: list[dict], *keys: str) -> dict:
    return {tuple(row[k] for k in keys): row["n"] for row in rows}


def _measure(
    key: str, current: int, previous: int, totals: dict[str, int], binary: bool = False
) -> EdaMeasure:
    n, p = totals["current"], totals["previous"]
    return EdaMeasure(
        key=key,
        current=current,
        previous=previous,
        current_total=n,
        previous_total=p,
        psi=binary_psi(previous, p, current, n) if binary else None,
    )


def _hist_psi(rows: list[EdaMeasure]) -> float | None:
    if not rows or not (rows[0].previous_total and rows[0].current_total):
        return None
    return psi(
        [r.previous / r.previous_total for r in rows], [r.current / r.current_total for r in rows]
    )


def overview(c: Cohorts) -> list[EdaSection]:
    members, bind = c.vaccine_members("manufacturer")
    rows = c.query(
        f"""
        , brands as ({members}), brand_group as (
            select period, report_key,
                   case when count(*) > 1 then 'MULTIPLE' else min(bucket) end as bucket
            from brands group by 1, 2
        ), buckets as (
            select period, 'age_group' as kind, age_group as bucket from cohort
            union all select period, 'sex', sex from cohort
            union all select c.period, 'manufacturer', coalesce(b.bucket,'UNKNOWN')
                from cohort c left join brand_group b using(period,report_key)
        )
        select period, kind, bucket, count(*) as n from buckets group by 1,2,3
    """,
        bind,
    )
    counts = _index(rows, "kind", "bucket", "period")
    result = []
    for kind in ("age_group", "sex", "manufacturer"):
        groups = sorted({row["bucket"] for row in rows if row["kind"] == kind})
        measures = [
            _measure(
                g,
                counts.get((kind, g, "current"), 0),
                counts.get((kind, g, "previous"), 0),
                c.totals,
            )
            for g in groups
        ]
        result.append(EdaSection(key=kind, rows=measures, psi=_hist_psi(measures)))
    result.append(_overall_outcomes(c))
    return result


def _overall_outcomes(c: Cohorts) -> EdaSection:
    """Tỷ trọng báo cáo có từng cờ kết cục trên toàn bộ báo cáo của kỳ (cờ không loại trừ nhau)."""
    flags = ", ".join(
        f"count(*) filter (where c.{col}) as {key}" for key, col in OUTCOME_COLUMN.items()
    )
    rows = {r["period"]: r for r in c.query(f"select c.period, {flags} from cohort c group by 1")}
    current, previous = (rows.get(p, {}) for p in PERIODS)
    return EdaSection(
        key="outcome",
        rows=[
            _measure(key, current.get(key, 0), previous.get(key, 0), c.totals, binary=True)
            for key in OUTCOME_COLUMN
        ],
    )


def frequency(c: Cohorts) -> tuple[list[EdaSection], list[dict]]:
    terms = c.terms()
    rows = c.query(
        """
        select c.period, s.symptom, count(distinct c.report_key) as n
        from cohort c join analytics.mart_report_symptom s using(report_key)
        where s.symptom = any(:terms) group by 1,2
    """,
        {"terms": terms},
    )
    counts = _index(rows, "period", "symptom")
    members, bind = c.vaccine_members("manufacturer")
    split = c.query(
        f"""
        , membership as ({members})
        select s.symptom, m.bucket as manufacturer, count(distinct m.report_key) as reports
        from membership m join analytics.mart_report_symptom s using(report_key)
        where m.period = 'current' and s.symptom = any(:terms) and m.bucket = any(:manufacturers)
        group by 1,2
    """,
        {**bind, "terms": terms, "manufacturers": list(MFR)},
    )
    measures = [
        _measure(
            term,
            counts.get(("current", term), 0),
            counts.get(("previous", term), 0),
            c.totals,
            binary=True,
        )
        for term in terms
    ]
    return [EdaSection(key="frequency", rows=measures), *_previous_top(c, terms)], split


def _previous_top(c: Cohorts, terms: list[str]) -> list[EdaSection]:
    """Triệu chứng thuộc top kỳ trước nhưng rơi khỏi top kỳ này (cho slope chart)."""
    if c.f.symptom or not c.has_reference:
        return []
    rows = c.query(
        """
        , top as (
            select s.symptom from cohort c join analytics.mart_report_symptom s using(report_key)
            where c.period = 'previous'
            group by 1 order by count(distinct c.report_key) desc, 1 limit 10
        )
        select c.period, s.symptom, count(distinct c.report_key) as n
        from cohort c join analytics.mart_report_symptom s using(report_key)
        where s.symptom in (select symptom from top) and s.symptom <> all(:terms)
        group by 1,2
    """,
        {"terms": terms},
    )
    counts = _index(rows, "period", "symptom")
    dropped = sorted({r["symptom"] for r in rows})
    measures = [
        _measure(
            t,
            counts.get(("current", t), 0),
            counts.get(("previous", t), 0),
            c.totals,
            binary=True,
        )
        for t in dropped
    ]
    return [EdaSection(key="previous_top", rows=measures)] if measures else []


def onset(c: Cohorts) -> list[EdaSection]:
    terms = c.terms(onset=True)
    rows = c.query(
        f"""
        select c.period, s.symptom, {ONSET_CASE} as bucket, count(distinct c.report_key) as n
        from cohort c join analytics.mart_report_symptom s using(report_key)
        where s.symptom = any(:terms) and s.numdays >= 0 group by 1,2,3
    """,
        {"terms": terms},
    )
    counts = _index(rows, "symptom", "period", "bucket")
    result = []
    for term in terms:
        totals = {p: sum(counts.get((term, p, band), 0) for band in BANDS) for p in PERIODS}
        measures = [
            _measure(
                b, counts.get((term, "current", b), 0), counts.get((term, "previous", b), 0), totals
            )
            for b in BANDS
        ]
        result.append(EdaSection(key=term, rows=measures, psi=_hist_psi(measures)))
    return result


def outcomes(c: Cohorts) -> list[EdaSection]:
    terms = c.terms()
    flags = ", ".join(
        f"count(distinct c.report_key) filter (where c.{col}) as {key}"
        for key, col in OUTCOME_COLUMN.items()
    )
    rows = c.query(
        f"""
        select c.period, s.symptom, count(distinct c.report_key) as n, {flags}
        from cohort c join analytics.mart_report_symptom s using(report_key)
        where s.symptom = any(:terms) group by 1,2
    """,
        {"terms": terms},
    )
    lookup = {(row["symptom"], row["period"]): row for row in rows}
    result = []
    for term in terms:
        current, previous = (lookup.get((term, p), {}) for p in PERIODS)
        totals = {"current": current.get("n", 0), "previous": previous.get("n", 0)}
        result.append(
            EdaSection(
                key=term,
                rows=[
                    _measure(key, current.get(key, 0), previous.get(key, 0), totals, binary=True)
                    for key in OUTCOME_COLUMN
                ],
            )
        )
    return result


def cooccurrence(c: Cohorts) -> list[EdaSection]:
    terms = sorted(c.terms(include_pair=True))
    rows = c.query(
        """
        , terms as materialized (
            select distinct c.period, c.report_key, s.symptom from cohort c
            join analytics.mart_report_symptom s using(report_key) where s.symptom = any(:terms)
        )
        select a.period, a.symptom as left_term,b.symptom as right_term,count(*) as n
        from terms a join terms b using(period,report_key)
        where a.symptom < b.symptom group by 1,2,3
    """,
        {"terms": terms},
    )
    counts = _index(rows, "period", "left_term", "right_term")
    measures = [
        _measure(
            f"{a} × {b}",
            counts.get(("current", a, b), 0),
            counts.get(("previous", a, b), 0),
            c.totals,
            binary=True,
        ).model_copy(update={"pair": (a, b)})
        for a, b in combinations(terms, 2)
        if not c.f.symptom or c.f.symptom in (a, b)
    ]
    measures.sort(
        key=lambda row: abs(
            (row.current / row.current_total if row.current_total else 0)
            - (row.previous / row.previous_total if row.previous_total else 0)
        ),
        reverse=True,
    )
    return [EdaSection(key="cooccurrence", rows=measures)]


def by_group(c: Cohorts, group: EdaGroup) -> list[EdaSection]:
    members, args = (
        c.vaccine_members(group)
        if group in ("product", "manufacturer", "dose_series")
        else (f"select period, report_key, {group}::text as bucket from cohort", {})
    )
    terms = c.terms()
    rows = c.query(
        f"""
        , membership as materialized ({members}), buckets as (
            select bucket from membership group by 1 order by count(distinct report_key) desc, 1 limit 10
        ), members as materialized (
            select period, report_key, case when b.bucket is null then '(Other)' else m.bucket end bucket
            from membership m left join buckets b using(bucket) group by 1,2,3
        ), denominators as (
            select period, bucket, count(*) as total from members group by 1,2
        ), counts as (
            select m.period, m.bucket, s.symptom, count(distinct m.report_key) as n
            from members m join analytics.mart_report_symptom s using(report_key)
            where s.symptom = any(:terms) group by 1,2,3
        )
        select d.period, d.bucket, terms.symptom, d.total, coalesce(c.n,0) as n
        from denominators d cross join unnest(cast(:terms as text[])) terms(symptom)
        left join counts c using(period,bucket,symptom)
    """,
        {**args, "terms": terms},
    )
    buckets = sorted({row["bucket"] for row in rows})
    counts = {(row["symptom"], row["bucket"], row["period"]): row for row in rows}
    result = []
    for term in terms:
        measures = []
        for bucket in buckets:
            current, previous = (counts.get((term, bucket, p), {}) for p in PERIODS)
            measures.append(
                _measure(
                    bucket,
                    current.get("n", 0),
                    previous.get("n", 0),
                    {
                        "current": current.get("total", 0),
                        "previous": previous.get("total", 0),
                    },
                )
            )
        reference = [r.previous / r.previous_total if r.previous_total else 0 for r in measures]
        observed = [r.current / r.current_total if r.current_total else 0 for r in measures]
        # Smooth normalized conditional rates (as in the notebook) before computing PSI.
        ref_total, cur_total = sum(reference), sum(observed)
        signal = (
            psi([v / ref_total for v in reference], [v / cur_total for v in observed])
            if ref_total and cur_total
            else None
        )
        result.append(EdaSection(key=term, rows=measures, psi=signal))
    return result

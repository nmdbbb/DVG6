"""Screen increases in reported terms across consecutive, equal-day VAERS windows."""

import json
from dataclasses import asdict, replace
from datetime import timedelta
from hashlib import sha256
from math import exp, log, sqrt

from fastapi import HTTPException
from sqlalchemy import Connection, text

from api.schemas.signals import SignalEvidence, SignalList, SignalPeriod, SignalRule
from api.services.query import (
    Filters,
    fetch_rows,
    known_product,
    predicates,
    vaccine_clauses,
    vaccine_relation,
    where_sql,
)

RULE = SignalRule(
    version="vaers-report-count-v1",
    min_observed=20,
    min_reference=10,
    min_increase=10,
    min_ratio=1.5,
)
EXCLUDED_TERMS = ["No adverse event", "Immunisation"]
DISPROPORTIONALITY_RULE = SignalRule(
    version="vaers-product-reporting-v1",
    min_observed=5,
    min_reference=1,
    min_increase=0,
    min_ratio=2.0,
)
LEGACY_SCOPE_KEYS = {
    "recv_from",
    "recv_to",
    "manufacturer",
    "product",
    "age_group",
    "sex",
    "symptom",
    "outcome",
}

DEFAULT_DAYS = 28
DISPLAY_LIMIT = 30


def warehouse_version(conn: Connection) -> str:
    return conn.execute(
        text(
            """
        select concat_ws(':', pg_relation_filenode('analytics.mart_report'::regclass),
                              pg_relation_filenode('analytics.mart_report_symptom'::regclass),
                              pg_relation_filenode('analytics.mart_report_vaccine'::regclass))
    """
        )
    ).scalar_one()


def _identity(version: str, f: Filters, evidence: dict) -> str:
    scope = {
        key: value
        for key, value in asdict(f).items()
        if key in LEGACY_SCOPE_KEYS or value is not None
    }
    return sha256(
        json.dumps([version, scope, evidence], sort_keys=True, default=str).encode()
    ).hexdigest()


def find_signals(conn: Connection, f: Filters, version: str) -> SignalList:
    if any(value and not 1900 <= value.year <= 2100 for value in (f.recv_from, f.recv_to)):
        raise HTTPException(422, "Ngày nhận báo cáo phải nằm trong khoảng 1900–2100.")
    first, last = conn.execute(
        text("select min(recvdate), max(recvdate) from analytics.mart_report")
    ).one()
    if not first:
        return SignalList(
            current=None, reference=None, covered=False, rule=RULE, total=0, signals=[]
        )
    end = f.recv_to or last
    start = f.recv_from or end - timedelta(days=DEFAULT_DAYS - 1)
    if f.recv_from and not f.recv_to:
        end = min(last, start + timedelta(days=DEFAULT_DAYS - 1))
    if end < start:
        raise HTTPException(422, "Không có kỳ hợp lệ cho ngày bắt đầu đã chọn.")
    current = SignalPeriod(start=start, end=end)
    reference = SignalPeriod(
        start=start - (end - start) - timedelta(days=1), end=start - timedelta(days=1)
    )
    result = SignalList(
        current=current,
        reference=reference,
        covered=first <= reference.start and end <= last,
        rule=RULE,
        total=0,
        signals=[],
    )
    if not result.covered:
        return result

    cohort = replace(f, recv_from=start, recv_to=end)
    clauses, params = predicates(replace(cohort, recv_from=reference.start), "s")
    clauses.append("s.symptom <> all(:excluded)")
    params.update(
        split=start,
        excluded=EXCLUDED_TERMS,
        min_observed=RULE.min_observed,
        min_reference=RULE.min_reference,
        min_increase=RULE.min_increase,
        min_ratio=RULE.min_ratio,
    )
    if f.symptom:
        clauses.append("s.symptom = :selected")
        params["selected"] = f.symptom
    rows = fetch_rows(
        conn,
        f"""
        with counts as (
            select s.symptom,
                   count(distinct s.report_key) filter (where s.recvdate >= :split) as observed,
                   count(distinct s.report_key) filter (where s.recvdate < :split) as reference_count
            from analytics.mart_report_symptom s{where_sql(clauses)}
            group by s.symptom
        )
        select symptom, observed, reference_count, count(*) over () as total
        from counts
        where observed >= :min_observed and reference_count >= :min_reference
          and observed - reference_count >= :min_increase
          and observed >= reference_count * :min_ratio
        order by observed - reference_count desc, symptom
    """,
        params,
    )
    report_filters, report_params = predicates(
        replace(cohort, recv_from=reference.start, symptom=None), "r"
    )
    totals = (
        conn.execute(
            text(
                f"""
        select count(*) filter (where r.recvdate >= :split) as observed_total,
               count(*) filter (where r.recvdate < :split) as reference_total
        from analytics.mart_report r{where_sql(report_filters)}
    """
            ),
            {**report_params, "split": start},
        )
        .mappings()
        .one()
    )
    for row in rows:
        evidence = {
            "symptom": row["symptom"],
            "current": current.model_dump(mode="json"),
            "reference": reference.model_dump(mode="json"),
            "observed": row["observed"],
            "reference_count": row["reference_count"],
            "rule": RULE.model_dump(mode="json"),
        }
        unique = _identity(version, replace(cohort, symptom=row["symptom"]), evidence)
        result.signals.append(SignalEvidence(id=unique, **evidence, **totals))
    if rows:
        result.total = rows[0]["total"]
    return result


def find_disproportionality(conn: Connection, f: Filters, version: str) -> SignalList:
    """Count mutually exclusive product groups at report grain and screen their 2x2 tables."""
    if any(value and not 1900 <= value.year <= 2100 for value in (f.recv_from, f.recv_to)):
        raise HTTPException(422, "Ngày nhận báo cáo phải nằm trong khoảng 1900–2100.")
    lower, upper = conn.execute(
        text("select min(recvdate), max(recvdate) from analytics.mart_report")
    ).one()
    result = SignalList(
        current=None,
        reference=None,
        covered=False,
        rule=DISPROPORTIONALITY_RULE,
        total=0,
        signals=[],
    )
    if not lower:
        result.reason = "Kho chưa có báo cáo VAERS."
        return result
    end = f.recv_to or upper
    start = f.recv_from or end - timedelta(days=DEFAULT_DAYS - 1)
    if f.recv_from and not f.recv_to:
        end = min(upper, start + timedelta(days=DEFAULT_DAYS - 1))
    if start < lower or end > upper or end < start:
        result.reason = "Kho chưa bao phủ đầy đủ khoảng ngày đang xem."
        return result
    period = SignalPeriod(start=start, end=end)
    result.current = result.reference = period
    if (
        not f.product
        or f.product.upper() == "UNKNOWN"
        or "(UNKNOWN)" in f.product.upper()
        or f.exclude_product
    ):
        result.reason = "Chọn một sản phẩm vắc xin cụ thể trong bộ lọc để tính ROR và PRR."
        return result

    cohort = replace(f, recv_from=start, recv_to=end)
    base = replace(cohort, product=None, symptom=None)
    clauses, params = predicates(base, "r")
    vaccine_conditions, vaccine_params = vaccine_clauses(base, "v")
    vaccine_conditions.append(known_product("v"))
    term_condition = "and s.symptom = :term" if f.symptom else ""
    relation = vaccine_relation(base)
    rows = fetch_rows(
        conn,
        f"""
        with reports as materialized (
            select r.report_key from analytics.mart_report r{where_sql(clauses)}
        ), membership as materialized (
            select v.report_key, bool_or(v.product = :target) as exposed
            from {relation} v join reports r using(report_key)
            {where_sql(vaccine_conditions)}
            group by v.report_key
        ), totals as (
            select count(*) filter (where exposed) as target_total,
                   count(*) filter (where not exposed) as reference_total from membership
        ), cells as (
            select s.symptom,
                   count(distinct m.report_key) filter (where m.exposed) as a,
                   count(distinct m.report_key) filter (where not m.exposed) as c
            from membership m join analytics.mart_report_symptom s using(report_key)
            where s.symptom <> all(:excluded) {term_condition}
            group by 1
        )
        select totals.*, cells.* from totals left join cells on true
    """,
        {
            **params,
            **vaccine_params,
            "excluded": EXCLUDED_TERMS,
            "target": f.product,
            "term": f.symptom,
        },
    )

    if not rows or min(rows[0]["target_total"], rows[0]["reference_total"]) == 0:
        result.reason = (
            "Bộ lọc hiện tại chưa có báo cáo cho cả sản phẩm chọn và nhóm sản phẩm khác."
        )
        return result
    rule = DISPROPORTIONALITY_RULE
    result.covered = True
    candidates = []
    for row in rows:
        a, c = row["a"], row["c"]
        n1, n0 = row["target_total"], row["reference_total"]
        if a is None or c is None or a < rule.min_observed or c < rule.min_reference:
            continue
        b, d = n1 - a, n0 - c
        if min(b, d) <= 0:
            continue
        prr = (a / n1) / (c / n0)
        ror = (a * d) / (b * c)
        width = 1.96 * sqrt(1 / a + 1 / b + 1 / c + 1 / d)
        low, high = exp(log(ror) - width), exp(log(ror) + width)
        if prr < rule.min_ratio or low <= 1:
            continue
        data = dict(
            symptom=row["symptom"],
            current=period.model_dump(mode="json"),
            reference=period.model_dump(mode="json"),
            method="disproportionality",
            product=f.product,
            observed=a,
            reference_count=c,
            observed_total=n1,
            reference_total=n0,
            prr=prr,
            ror=ror,
            ror_low=low,
            ror_high=high,
            rule=rule.model_dump(mode="json"),
        )
        key = _identity(version, replace(cohort, symptom=row["symptom"]), data)
        candidates.append(SignalEvidence(id=key, **data))
    candidates.sort(key=lambda s: (-(s.ror_low or 0), -s.observed, s.symptom))
    result.total = len(candidates)
    result.signals = candidates
    return result


def find_signal(
    conn: Connection, f: Filters, method: str, version: str, key: str
) -> SignalEvidence | None:
    compute = find_disproportionality if method == "disproportionality" else find_signals
    return next((item for item in compute(conn, f, version).signals if item.id == key), None)

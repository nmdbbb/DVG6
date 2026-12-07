"""Trang bác sĩ: hồ sơ một triệu chứng sau tiêm (mức độ nghiêm trọng, thời gian khởi phát, phổ biến theo nhóm, hay đi cùng).

Chỉ đọc analytics.mart_* (role api_reader). Mọi số là số báo cáo VAERS tự nguyện, không phải tỷ lệ mắc và không thay thế
chẩn đoán. Toàn bộ dữ liệu (không lọc ngày). Định nghĩa dùng lại của /explore: NGHIÊM TRỌNG = nhập viện HOẶC đe dọa tính mạng
HOẶC khuyết tật HOẶC tử vong (cấp cứu không tính); khởi phát như A9; lift như A11.

Cache như /explore: khối lõi (nghiêm trọng, khởi phát, hay đi cùng) không phụ thuộc `by`, nên đổi chiều "phổ biến theo nhóm"
chỉ tính lại khối phổ biến.
"""

from __future__ import annotations

from dataclasses import asdict, replace
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import Connection, text

from api.cache import cached
from api.deps import get_conn, require_role
from api.schemas.common import Envelope, envelope
from api.schemas.doctor import PrevalenceBy, SymptomProfile
from api.services.query import (
    OUTCOMES,
    Filters,
    fetch_rows,
    latest_as_of,
    predicates,
    where_sql,
)


def require_active_dataset_release(conn: Connection = Depends(get_conn)) -> None:
    """Once release tracking starts, prevent the doctor page from serving a withdrawn dataset."""
    row = (
        conn.execute(
            text(
                """
            select count(*) as releases,
                   count(*) filter (where status = 'published') as active
            from meta.dataset_release
            """
            )
        )
        .mappings()
        .one()
    )
    if row["releases"] and not row["active"]:
        raise HTTPException(503, "Hiện không có phiên bản dữ liệu đang được phát hành cho bác sĩ.")


router = APIRouter(
    prefix="/doctor",
    tags=["doctor"],
    dependencies=[
        Depends(require_role("doctor", "admin")),
        Depends(require_active_dataset_release),
    ],
)

SMALL_SAMPLE_N = 20
ONSET_FIRST_DAYS = 7
ONSET_OVERFLOW_DAY = 21
CO_REPORTED_TOP = 5
SOURCE = "analytics.mart_report_symptom"

# Cột nhóm của "phổ biến theo nhóm" (hằng số, không đến từ người dùng). r = mart_report, s = mart_report_symptom.
SIMPLE_GROUPS = {
    "age_group": ("r.age_group", "s.age_group"),
    "sex": ("r.sex", "s.sex"),
    "report_year": (
        "coalesce(r.report_year::text, 'UNKNOWN')",
        "coalesce(extract(year from s.recvdate)::int::text, 'UNKNOWN')",
    ),
}
ORDERED_BY_DIMENSION = (
    "age_group",
    "sex",
)  # thứ tự tự nhiên lấy từ mart_dimension_value.sort_order


def _share(n: int, denominator: int) -> float | None:
    return 100.0 * n / denominator if denominator else None


def _count_share(n: int, denominator: int) -> dict:
    return {"n_reports": n, "pct": _share(n, denominator), "denominator": denominator}


def _core(conn: Connection, f: Filters) -> dict:
    """Nghiêm trọng, khởi phát, hay đi cùng cho triệu chứng f.symptom trong bối cảnh (hãng, tuổi, giới)."""
    sw, sp = predicates(f, "s")
    sw.append("s.symptom = :symptom")
    sp["symptom"] = f.symptom
    clauses = where_sql(sw)

    row = fetch_rows(
        conn,
        f"""
        select count(*)::bigint as n,
               count(*) filter (where s.hospital)::bigint as hospitalized,
               count(*) filter (where s.er_visit)::bigint as er_visit,
               count(*) filter (where s.life_threatening)::bigint as life_threatening,
               count(*) filter (where s.disabled)::bigint as disability,
               count(*) filter (where s.died)::bigint as death,
               count(*) filter (
                   where s.hospital or s.life_threatening or s.disabled or s.died
               )::bigint as serious,
               count(s.numdays)::bigint as n_valid,
               count(*) filter (where s.numdays between 0 and {ONSET_FIRST_DAYS})::bigint as n_within_7d,
               percentile_cont(0.25) within group (order by s.numdays) as q1_days,
               percentile_cont(0.50) within group (order by s.numdays) as median_days,
               percentile_cont(0.75) within group (order by s.numdays) as q3_days
        from analytics.mart_report_symptom s{clauses}
        """,
        sp,
    )[0]
    n = row["n"]

    hist = {}
    if row["n_valid"]:
        hist = {
            r["day"]: r["n_reports"]
            for r in fetch_rows(
                conn,
                f"""
                select least(s.numdays, {ONSET_OVERFLOW_DAY})::int as day, count(*)::bigint as n_reports
                from analytics.mart_report_symptom s{where_sql([*sw, "s.numdays is not null"])}
                group by 1
                """,
                sp,
            )
        }

    cw, cp = predicates(replace(f, symptom=None), "r")
    context_reports = conn.execute(
        text(f"select count(*) from analytics.mart_report r{where_sql(cw)}"),
        cp,
    ).scalar()

    co: list[dict] = []
    if n:
        top = fetch_rows(
            conn,
            f"""
            with c as (select s.report_key from analytics.mart_report_symptom s{clauses})
            select o.symptom, count(*)::bigint as n_reports
            from c join analytics.mart_report_symptom o on o.report_key = c.report_key
            where o.symptom <> :symptom
            group by o.symptom
            order by n_reports desc, o.symptom
            limit {CO_REPORTED_TOP}
            """,
            sp,
        )
        if top:
            bw, bp = predicates(replace(f, symptom=None), "s")
            bw.append("s.symptom = any(:names)")
            bp["names"] = [t["symptom"] for t in top]
            totals = {
                r["symptom"]: r["n_b"]
                for r in fetch_rows(
                    conn,
                    f"""
                    select s.symptom, count(*)::bigint as n_b
                    from analytics.mart_report_symptom s{where_sql(bw)}
                    group by s.symptom
                    """,
                    bp,
                )
            }
            for t in top:
                nb = totals.get(t["symptom"], 0)
                lift = (t["n_reports"] * context_reports) / (n * nb) if n and nb else None
                co.append({**t, "pct": _share(t["n_reports"], n), "lift": lift})

    return {
        "symptom": f.symptom,
        "n": n,
        "context_reports": context_reports,
        "small_sample": n < SMALL_SAMPLE_N,
        "small_sample_threshold": SMALL_SAMPLE_N,
        "severity": {
            "flags": [{"outcome": o, **_count_share(row[o], n)} for o in OUTCOMES],
            "serious": _count_share(row["serious"], n),
        },
        "onset": {
            "n_valid": row["n_valid"],
            "median_days": row["median_days"],
            "q1_days": row["q1_days"],
            "q3_days": row["q3_days"],
            "n_within_7d": row["n_within_7d"],
            "pct_within_7d": _share(row["n_within_7d"], row["n_valid"]),
            "overflow_day": ONSET_OVERFLOW_DAY,
            "histogram": [
                {"day": d, "n_reports": hist.get(d, 0)} for d in range(ONSET_OVERFLOW_DAY + 1)
            ],
        },
        "co_reported": co,
    }


def _prevalence(conn: Connection, f: Filters, by: str) -> list[dict]:
    """% báo cáo có triệu chứng theo nhóm `by`. Bộ lọc cùng chiều với `by` bị bỏ để các nhóm so sánh được với nhau."""
    ctx = replace(f, symptom=None)
    if by == "manufacturer":
        ctx = replace(ctx, manufacturer=None)
    elif by in ("age_group", "sex"):
        ctx = replace(ctx, **{by: None})
    rw, rp = predicates(ctx, "r")
    sw, sp = predicates(ctx, "s")
    sw.append("s.symptom = :symptom")
    sp["symptom"] = f.symptom

    if by == "manufacturer":
        denominators = fetch_rows(
            conn,
            f"""
            select v.manufacturer as grp, count(distinct r.report_key)::bigint as n
            from analytics.mart_report r
            join analytics.mart_report_vaccine v on v.report_key = r.report_key{where_sql(rw)}
            group by 1
            """,
            rp,
        )
        numerators = fetch_rows(
            conn,
            f"""
            select v.manufacturer as grp, count(distinct s.report_key)::bigint as n
            from analytics.mart_report_symptom s
            join analytics.mart_report_vaccine v on v.report_key = s.report_key{where_sql(sw)}
            group by 1
            """,
            sp,
        )
    else:
        rexpr, sexpr = SIMPLE_GROUPS[by]
        denominators = fetch_rows(
            conn,
            f"select {rexpr} as grp, count(*)::bigint as n from analytics.mart_report r{where_sql(rw)} group by 1",
            rp,
        )
        numerators = fetch_rows(
            conn,
            f"select {sexpr} as grp, count(*)::bigint as n from analytics.mart_report_symptom s{where_sql(sw)} group by 1",
            sp,
        )

    have = {r["grp"]: r["n"] for r in numerators}
    rows = [
        {
            "group": d["grp"],
            "group_reports": d["n"],
            "symptom_reports": have.get(d["grp"], 0),
            "pct": _share(have.get(d["grp"], 0), d["n"]),
        }
        for d in denominators
    ]
    if by in ORDERED_BY_DIMENSION:
        order = {
            r["value"]: r["sort_order"]
            for r in fetch_rows(
                conn,
                "select value, sort_order from analytics.mart_dimension_value where dimension = :dim",
                {"dim": by},
            )
        }
        rows.sort(key=lambda r: (order.get(r["group"], 99), r["group"]))
    else:
        rows.sort(key=lambda r: (-(r["pct"] or 0.0), r["group"]))
    return rows


@router.get(
    "/symptom-profile",
    response_model=Envelope[SymptomProfile],
    summary="Hồ sơ một triệu chứng sau tiêm cho bác sĩ",
    description=(
        "Một lần gọi trả: `n` báo cáo có triệu chứng (theo bối cảnh hãng, nhóm tuổi, giới tính tùy chọn); mức độ nghiêm trọng "
        "(từng cờ và NGHIÊM TRỌNG = nhập viện HOẶC đe dọa tính mạng HOẶC khuyết tật HOẶC tử vong, cấp cứu không tính, mẫu số = n); "
        "thời gian khởi phát (trung vị, Q1, Q3, % trong 7 ngày đầu, histogram 0 đến 21+ ngày; mẫu số = báo cáo có ngày hợp lệ); "
        "% báo cáo có triệu chứng theo nhóm `by` (bộ lọc cùng chiều với `by` bị bỏ; một báo cáo ghi nhiều hãng vắc xin được "
        "tính ở mỗi hãng); 5 triệu chứng hay được báo cáo cùng với % và lift. `small_sample` = n < ngưỡng trong phản hồi. "
        "Toàn bộ dữ liệu, không lọc ngày. Số báo cáo tự nguyện, không phải tỷ lệ mắc. Triệu chứng không có báo cáo nào trả n = 0."
    ),
)
def symptom_profile(
    symptom: Annotated[
        str,
        Query(min_length=1, max_length=300, description="Tên triệu chứng chuẩn (khớp chính xác)."),
    ],
    manufacturer: Annotated[str | None, Query(max_length=100)] = None,
    age_group: Annotated[str | None, Query(max_length=20)] = None,
    sex: Annotated[str | None, Query(max_length=40)] = None,
    by: PrevalenceBy = "manufacturer",
    conn: Connection = Depends(get_conn),
):
    f = Filters(
        symptom=symptom,
        manufacturer=manufacturer or None,
        age_group=age_group or None,
        sex=sex or None,
    )
    as_of = latest_as_of(conn)
    core = cached("doctor_core", asdict(f), as_of, lambda: _core(conn, f))
    prevalence = cached(
        "doctor_prevalence", {**asdict(f), "by": by}, as_of, lambda: _prevalence(conn, f, by)
    )
    data = {**core, "prevalence_by": by, "prevalence": prevalence}
    return envelope(data, SOURCE, as_of)

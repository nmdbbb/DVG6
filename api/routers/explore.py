"""Trang Khám phá: bộ lọc dimension và các phân tích báo cáo VAERS (A1, A9-A12, xu hướng).

Chỉ đọc analytics.mart_* (role api_reader). Mọi số là số báo cáo, không phải tỷ lệ mắc hay bằng chứng nhân quả.

Quy tắc tham số `symptom`:
- /explore/trend: `symptom` lọc tập báo cáo (chỉ báo cáo có triệu chứng này).
- A1, A9, A10, A11, A12: `symptom` chọn triệu chứng được hiển thị; mẫu số vẫn là cả tập báo cáo đang lọc.
"""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Path, Query
from sqlalchemy import Connection, text

from api.deps import get_conn, require_role
from api.explore_sql import Filters, cohort_sql, get_filters, latest_as_of
from api.schemas.common import Envelope, envelope
from api.schemas.explore import DimensionValue, SymptomFrequency

router = APIRouter(tags=["explore"], dependencies=[Depends(require_role("doctor", "admin"))])

Dimension = Literal[
    "manufacturer", "product", "age_group", "sex", "symptom", "report_year", "outcome"
]

# Ba nhà sản xuất của run_a1 (OTHER và UNKNOWN bị loại khỏi A1, như notebook).
A1_MANUFACTURERS = ("PFIZER-BIONTECH", "MODERNA", "JANSSEN")


@router.get(
    "/dimensions/{dim}",
    response_model=Envelope[list[DimensionValue]],
    summary="Giá trị một dimension cho dropdown",
    description=(
        "Giá trị kèm số báo cáo, từ analytics.mart_dimension_value. UNKNOWN luôn có. "
        "`q` lọc theo chuỗi con (không phân biệt hoa thường); `limit` giới hạn số dòng "
        "(triệu chứng có hàng nghìn giá trị nên sắp theo số báo cáo giảm dần)."
    ),
)
def dimension_values(
    dim: Dimension = Path(description="Dimension cần liệt kê."),
    q: str | None = Query(None, max_length=100, description="Lọc theo chuỗi con của giá trị."),
    limit: int = Query(200, ge=1, le=1000),
    conn: Connection = Depends(get_conn),
):
    rows = (
        conn.execute(
            text(
                """
                select value, label, n_reports
                from analytics.mart_dimension_value
                where dimension = :dim
                  and (cast(:q as text) is null or strpos(lower(value), lower(:q)) > 0)
                order by sort_order, n_reports desc, value
                limit :limit
                """
            ),
            {"dim": dim, "q": q, "limit": limit},
        )
        .mappings()
        .all()
    )
    return envelope(
        [dict(r) for r in rows], "analytics.mart_dimension_value", latest_as_of(conn)
    )


@router.get(
    "/explore/symptom-frequency",
    response_model=Envelope[list[SymptomFrequency]],
    summary="A1: triệu chứng thường gặp theo nhà sản xuất",
    description=(
        "Top `top_n` triệu chứng (xếp theo số báo cáo khác nhau trong tập đang lọc) x nhà sản xuất "
        "PFIZER-BIONTECH / MODERNA / JANSSEN (OTHER, UNKNOWN bị loại như run_a1). "
        "Mẫu số mỗi nhà sản xuất = số báo cáo khác nhau có vắc xin của hãng đó trong tập đang lọc; "
        "một báo cáo ghi nhiều hãng được tính ở từng hãng. Đây là số báo cáo, không phải tỷ lệ mắc.\n\n"
        "`symptom` chọn triệu chứng được hiển thị (thay cho top N); mẫu số vẫn là cả tập đang lọc. "
        "`manufacturer` còn giới hạn các hãng được hiển thị."
    ),
)
def symptom_frequency(
    top_n: int = Query(10, ge=1, le=50),
    f: Filters = Depends(get_filters),
    conn: Connection = Depends(get_conn),
):
    cohort, params = cohort_sql(f, symptom_filters_cohort=False)
    sql = f"""
        with cohort as ({cohort}),
        rm as (
            select distinct v.report_key, v.manufacturer
            from analytics.mart_report_vaccine v
            join cohort c on c.report_key = v.report_key
            where v.manufacturer = any(:manufacturers)
              and (cast(:manufacturer as text) is null or v.manufacturer = :manufacturer)
        ),
        totals as (
            select manufacturer, count(distinct report_key) as total
            from rm group by manufacturer
        ),
        chosen as (
            select s.symptom_key, s.symptom
            from analytics.mart_report_symptom s
            join cohort c on c.report_key = s.report_key
            where cast(:symptom as text) is null or s.symptom = :symptom
            group by s.symptom_key, s.symptom
            order by count(distinct s.report_key) desc, s.symptom_key
            limit :top_n
        )
        select ch.symptom, rm.manufacturer,
               count(distinct s.report_key)::bigint as n_reports,
               t.total::bigint as denominator,
               round(100.0 * count(distinct s.report_key) / nullif(t.total, 0), 3)::float8 as pct
        from analytics.mart_report_symptom s
        join chosen ch on ch.symptom_key = s.symptom_key
        join rm on rm.report_key = s.report_key
        join totals t on t.manufacturer = rm.manufacturer
        group by ch.symptom, rm.manufacturer, t.total
        order by ch.symptom, rm.manufacturer
    """
    params = {
        **params,
        "manufacturers": list(A1_MANUFACTURERS),
        "manufacturer": f.manufacturer,
        "symptom": f.symptom,
        "top_n": top_n,
    }
    rows = conn.execute(text(sql), params).mappings().all()
    return envelope([dict(r) for r in rows], "analytics.mart_report_symptom", latest_as_of(conn))

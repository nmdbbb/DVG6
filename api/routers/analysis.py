"""Kết quả phân tích đã tính sẵn (A3, A5) và mô hình dự báo đang chạy.

Chỉ đọc bảng analytics.analysis_* / model_* (role api_reader); không bao giờ đọc CSV lúc xử lý request. Bảng được
nạp bằng `python -m api.load_analysis_results` (layout: docs/analysis_results_contract.md). Bảng rỗng trả data=[]
với meta.as_of=null. Kết quả áp dụng cho toàn bộ tập dữ liệu, không theo bộ lọc/kỳ của trang Khám phá.
Liên hệ thống kê, không phải quan hệ nhân quả.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy import Connection, text

from api.deps import get_conn, require_role
from api.schemas.analysis import ActiveModel, Association, ModelMetric, Rule
from api.schemas.common import Envelope, envelope

router = APIRouter(
    prefix="/analysis", tags=["analysis"], dependencies=[Depends(require_role("doctor", "admin"))]
)

ASSOCIATION_SQL = text(
    """
    select analysis_version, as_of, pair_label, var_a, var_b, chi2, df, p_value, p_adjusted,
           cramers_v, n, min_expected_count, expected_cells_below_5
    from analytics.analysis_association
    where analysis_version = (
        select analysis_version from analytics.analysis_association
        order by as_of desc, loaded_at desc limit 1
    )
    order by cramers_v desc nulls last, pair_label
    """
)

RULES_SQL = text(
    """
    select analysis_version, as_of, antecedent, consequent, support, confidence, lift, n_reports,
           n_total_reports, min_support
    from analytics.analysis_rules
    where analysis_version = (
        select analysis_version from analytics.analysis_rules
        order by as_of desc, loaded_at desc limit 1
    )
      and (cast(:min_support as double precision) is null or support >= :min_support)
      and (cast(:min_lift as double precision) is null or lift >= :min_lift)
    order by lift desc, confidence desc, antecedent, consequent
    limit :limit
    """
)

ACTIVE_MODEL_SQL = text(
    """
    select model_version, status, target, trained_at, train_window
    from analytics.model_registry
    where status = 'active'
    """
)

METRICS_SQL = text(
    """
    select metric_name, metric_value, n, threshold, eval_window
    from analytics.model_metrics
    where model_version = :model_version
    order by metric_name
    """
)


@router.get(
    "/association",
    response_model=Envelope[list[Association]],
    summary="A3: kiểm định độc lập chi-square và Cramér's V",
)
def association(conn: Connection = Depends(get_conn)):
    """Phiên bản phân tích mới nhất, toàn bộ tập dữ liệu. Liên hệ thống kê, không phải nhân quả."""
    rows = [dict(r) for r in conn.execute(ASSOCIATION_SQL).mappings()]
    return envelope(
        rows, source="analytics.analysis_association", as_of=rows[0]["as_of"] if rows else None
    )


@router.get(
    "/rules",
    response_model=Envelope[list[Rule]],
    summary="A5: luật kết hợp giữa triệu chứng",
)
def rules(
    min_support: Annotated[
        float | None, Query(ge=0, le=1, description="Support tối thiểu (0-1).")
    ] = None,
    min_lift: Annotated[float | None, Query(ge=0, description="Lift tối thiểu.")] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 200,
    conn: Connection = Depends(get_conn),
):
    """Phiên bản phân tích mới nhất; sắp theo lift giảm dần. Nếu có thêm luật ngoài `limit`, tăng `limit`."""
    params = {"min_support": min_support, "min_lift": min_lift, "limit": limit}
    rows = [dict(r) for r in conn.execute(RULES_SQL, params).mappings()]
    return envelope(
        rows, source="analytics.analysis_rules", as_of=rows[0]["as_of"] if rows else None
    )


@router.get(
    "/model",
    response_model=Envelope[list[ActiveModel]],
    summary="Mô hình dự báo triệu chứng đang chạy và metric đánh giá",
)
def model(conn: Connection = Depends(get_conn)):
    """Rỗng (data=[]) khi chưa có mô hình active; ngược lại một phần tử gồm metric trên tập holdout theo thời gian."""
    row = conn.execute(ACTIVE_MODEL_SQL).mappings().first()
    if row is None:
        return envelope([], source="analytics.model_registry")
    metrics = [
        ModelMetric(**dict(m)).model_dump()
        for m in conn.execute(METRICS_SQL, {"model_version": row["model_version"]}).mappings()
    ]
    return envelope(
        [{**dict(row), "metrics": metrics}],
        source="analytics.model_registry",
        as_of=row["trained_at"],
    )

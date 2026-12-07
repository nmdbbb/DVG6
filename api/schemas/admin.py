from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field

from api.schemas.analysis import ModelMetric
from api.schemas.meta import Batch

# ---------------------------------------------------------------- summary


class LatestBatch(BaseModel):
    batch_id: UUID
    source_name: str
    source_mode: str
    status: str
    started_at: datetime
    finished_at: datetime | None


class QualityGate(BaseModel):
    run_id: UUID
    ran_at: datetime
    n_checks: int
    n_passed: int
    n_error_failed: int = Field(
        description="Số check mức error không đạt; khác 0 thì cổng chặn pipeline."
    )
    n_warning_failed: int
    passed: bool = Field(description="true khi không có check error nào không đạt.")


class ReportFlow(BaseModel):
    """Dòng chảy báo cáo từ raw đến core. Ba phần cộng lại bằng raw_rows."""

    raw_rows: int | None = Field(
        description="Số dòng raw.vaers_data theo lần profile gần nhất; null khi chưa có."
    )
    core_reports: int = Field(
        description="Báo cáo trong phạm vi, đã khử trùng lặp (analytics.mart_report)."
    )
    deduplicated: int = Field(
        description="Báo cáo trong phạm vi bị loại vì trùng lặp (mart_report_duplicate)."
    )
    out_of_scope: int | None = Field(
        description="Ngoài phạm vi nghiên cứu: không phải năm nhận 2021, không phải vắc xin COVID-19, không có triệu chứng "
        "(hoặc ID không hợp lệ). Đây là lọc theo phạm vi, KHÔNG phải dữ liệu xấu."
    )
    pct_out_of_scope: float | None = Field(description="100 * out_of_scope / raw_rows.")
    pct_deduplicated: float | None = Field(description="100 * deduplicated / raw_rows.")
    pct_core: float | None = Field(description="100 * core_reports / raw_rows.")
    raw_profiled_at: datetime | None = Field(description="Thời điểm profile số dòng raw.")


class ModelSummary(BaseModel):
    active_model_version: str | None
    target: str | None
    shift_alerts: int = Field(
        description="Số feature có alert=true ở cửa sổ hiện tại mới nhất của mô hình active."
    )
    current_window: str | None


class AdminSummary(BaseModel):
    latest_batch: LatestBatch | None
    quality: QualityGate | None
    reports: ReportFlow
    model: ModelSummary


# ---------------------------------------------------------------- batches


class AdminBatch(Batch):
    reloaded_at: datetime | None = Field(
        default=None,
        description="Chỉ với lô thất bại: lúc kết thúc của lô thành công đầu tiên cùng nguồn bắt đầu sau lô này (đã nạp lại). Lô thất bại vẫn là lịch sử.",
    )
    new_rows: int | None = Field(description="Dòng mới được ghi vào raw (row_count).")
    duplicates_skipped: int | None = Field(
        description="Dòng đã có trong raw (cùng _row_hash) nên bỏ qua: rows_fetched trừ row_count."
    )


class BatchQualityCheck(BaseModel):
    check_name: str
    severity: str
    passed: bool
    message: str | None


class AdminBatchDetail(AdminBatch):
    params: dict[str, Any] | None
    reports_in_mart: int = Field(
        description="Số báo cáo trong analytics.mart_report có batch_id này."
    )
    duplicates_in_mart: int = Field(description="Số báo cáo bị loại vì trùng lặp có batch_id này.")
    quality_checks: list[BatchQualityCheck]


# ---------------------------------------------------------------- changes


class Period(BaseModel):
    start: date
    end: date
    n: int = Field(description="Số báo cáo (khác nhau) nhận trong kỳ theo bộ lọc.")


class ChangePart(BaseModel):
    key: str = Field(
        description="Giá trị nhóm (age_group/sex), batch_id, 'dedup', 'unexplained' hoặc 'none' (không rõ lô)."
    )
    kind: Literal["group", "batch", "dedup", "unexplained"]
    label: str
    delta: int = Field(description="Phần đóng góp vào delta; tổng các phần bằng delta.")
    current: int | None
    previous: int | None
    source_name: str | None = None
    source_mode: str | None = None
    batch_status: str | None = None


class ChangeExplanation(BaseModel):
    metric: Literal["report_count"]
    view: Literal["drivers", "source"]
    by: Literal["age_group", "sex"] | None = Field(
        description="Chiều của view drivers; null ở view source."
    )
    symptom: str | None
    current: Period
    previous: Period
    delta: int
    delta_pct: float | None = Field(
        description="100 * delta / previous.n; null khi kỳ trước bằng 0."
    )
    complete: bool = Field(
        description="true khi các phần đối soát được toàn bộ delta (phần 'chưa giải thích' bằng 0)."
    )
    incomplete_reasons: list[str]
    scope_note: str
    parts: list[ChangePart]


class Contributor(BaseModel):
    report_key: int
    batch_id: UUID | None
    recvdate: date = Field(description="Ngày VAERS nhận báo cáo (khác thời điểm ta nạp dữ liệu).")
    period: Literal["current", "previous"]
    kind: Literal["report", "duplicate_removed"]
    kept_report_key: int | None = Field(
        description="Với báo cáo bị loại do trùng: báo cáo được giữ lại."
    )
    group: str | None = Field(description="Giá trị nhóm của báo cáo ở view drivers.")


class ContributorPage(BaseModel):
    total: int
    limit: int
    offset: int
    items: list[Contributor]


# ---------------------------------------------------------------- model


class ShiftRow(BaseModel):
    model_version: str
    feature: str
    psi: float
    unknown_rate: float | None
    n_baseline: int
    n_current: int
    baseline_window: str
    current_window: str
    alert: bool


class Decision(BaseModel):
    decision_id: int
    model_version: str
    action: Literal["approve", "reject"]
    note: str | None
    decided_by: str
    decided_at: datetime


class DecisionIn(BaseModel):
    model_version: str = Field(min_length=1, max_length=200)
    action: Literal["approve", "reject"]
    note: str | None = Field(default=None, max_length=1000)


class RegistryModel(BaseModel):
    model_version: str
    status: Literal["active", "candidate", "retired"]
    target: str
    trained_at: datetime
    train_window: str
    metrics: list[ModelMetric]
    decision: Decision | None = Field(
        description="Quyết định đã ghi (nếu có); chỉ ghi lại, không promote."
    )

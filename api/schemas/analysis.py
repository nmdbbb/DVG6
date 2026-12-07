from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class Association(BaseModel):
    analysis_version: str
    as_of: datetime = Field(
        description="Thời điểm chạy phân tích (không phải ngày VAERS nhận báo cáo)."
    )
    pair_label: str
    var_a: str
    var_b: str
    chi2: float
    df: int
    p_value: float
    p_adjusted: float | None = Field(description="p-value hiệu chỉnh Bonferroni.")
    cramers_v: float | None = Field(description="0 đến 1; độ mạnh liên hệ, không phải nhân quả.")
    n: int = Field(description="Số báo cáo trong bảng chéo.")
    min_expected_count: float | None
    expected_cells_below_5: int | None = Field(description="Số ô có tần suất kỳ vọng dưới 5.")


class Rule(BaseModel):
    analysis_version: str
    as_of: datetime
    antecedent: str = Field(description="Nếu có A.")
    consequent: str = Field(description="Thì có B.")
    support: float
    confidence: float
    lift: float
    n_reports: int = Field(description="Số báo cáo chứa cả A và B.")
    n_total_reports: int = Field(
        description="Mẫu số của support: tổng số báo cáo khi chạy phân tích."
    )
    min_support: float = Field(description="Ngưỡng support tối thiểu của lần khai thác.")


class ModelMetric(BaseModel):
    metric_name: str
    metric_value: float
    n: int = Field(description="Số mẫu holdout dùng tính metric.")
    threshold: float | None
    eval_window: str | None


class ActiveModel(BaseModel):
    model_version: str
    status: Literal["active"]
    target: str
    trained_at: datetime
    train_window: str
    metrics: list[ModelMetric]

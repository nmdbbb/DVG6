from __future__ import annotations

from pydantic import BaseModel, Field


class DimensionValue(BaseModel):
    value: str = Field(description="Giá trị gửi nguyên văn vào tham số lọc.")
    label: str = Field(description="Nhãn hiển thị.")
    n_reports: int = Field(description="Số báo cáo khác nhau có giá trị này.")


class SymptomFrequency(BaseModel):
    """Một ô (triệu chứng x nhà sản xuất) của A1."""

    symptom: str
    manufacturer: str
    n_reports: int = Field(description="Số báo cáo khác nhau có triệu chứng, trong nhóm nhà sản xuất.")
    denominator: int = Field(description="Số báo cáo khác nhau của nhà sản xuất đó trong tập đang lọc.")
    pct: float | None = Field(description="100 * n_reports / denominator, làm tròn 3 chữ số.")

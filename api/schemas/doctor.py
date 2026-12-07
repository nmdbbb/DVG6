from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

OutcomeName = Literal["hospitalized", "er_visit", "life_threatening", "disability", "death"]
PrevalenceBy = Literal["manufacturer", "age_group", "sex", "report_year"]


class CountShare(BaseModel):
    n_reports: int = Field(description="Số báo cáo trong nhóm đang xét có đặc điểm này.")
    pct: float | None = Field(
        description="100 * n_reports / denominator; null khi denominator = 0."
    )
    denominator: int = Field(
        description="Mẫu số: số báo cáo có triệu chứng (theo bối cảnh đã chọn)."
    )


class SeverityFlag(CountShare):
    outcome: OutcomeName


class Severity(BaseModel):
    flags: list[SeverityFlag] = Field(
        description="Năm cờ kết cục, theo thứ tự nhập viện, cấp cứu, đe dọa tính mạng, khuyết tật, tử vong."
    )
    serious: CountShare = Field(
        description="Báo cáo có ít nhất một cờ: nhập viện, đe dọa tính mạng, khuyết tật hoặc tử vong. Cấp cứu không tính."
    )


class OnsetBin(BaseModel):
    day: int = Field(
        description="Số ngày từ tiêm đến khởi phát; giá trị lớn nhất là ngày gộp (xem overflow_day)."
    )
    n_reports: int


class Onset(BaseModel):
    n_valid: int = Field(
        description="Số báo cáo có ngày tiêm và khởi phát hợp lệ: mẫu số của mọi số ở khối này."
    )
    median_days: float | None
    q1_days: float | None
    q3_days: float | None
    n_within_7d: int = Field(description="Báo cáo có khởi phát trong 0 đến 7 ngày sau tiêm.")
    pct_within_7d: float | None = Field(description="100 * n_within_7d / n_valid.")
    overflow_day: int = Field(
        description="Cột cuối của histogram gộp mọi ngày từ giá trị này trở lên (21+)."
    )
    histogram: list[OnsetBin] = Field(
        description="Từ ngày 0 đến overflow_day, đủ mọi cột kể cả cột 0."
    )


class PrevalenceRow(BaseModel):
    group: str = Field(description="Giá trị nhóm, gồm UNKNOWN.")
    group_reports: int = Field(description="Mẫu số: số báo cáo của nhóm (theo bối cảnh còn lại).")
    symptom_reports: int
    pct: float | None


class CoReported(BaseModel):
    symptom: str
    n_reports: int = Field(description="Số báo cáo có cả triệu chứng đang xem và triệu chứng này.")
    pct: float | None = Field(description="100 * n_reports / n.")
    lift: float | None = Field(
        description="(n_reports / N) / ((n / N) * (n_b / N)); N = báo cáo theo bối cảnh. Lớn hơn 1: đi cùng nhau nhiều hơn kỳ vọng."
    )


class SymptomProfile(BaseModel):
    symptom: str
    n: int = Field(description="Số báo cáo có triệu chứng này theo bối cảnh đã chọn.")
    context_reports: int = Field(description="N: số báo cáo theo bối cảnh (không xét triệu chứng).")
    small_sample: bool = Field(description="true khi n nhỏ hơn small_sample_threshold.")
    small_sample_threshold: int
    severity: Severity
    onset: Onset
    prevalence_by: PrevalenceBy
    prevalence: list[PrevalenceRow] = Field(
        description="Theo nhóm của prevalence_by; bộ lọc cùng chiều với prevalence_by bị bỏ qua để so sánh được các nhóm."
    )
    co_reported: list[CoReported]

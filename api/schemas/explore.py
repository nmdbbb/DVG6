from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

OutcomeName = Literal["hospitalized", "er_visit", "life_threatening", "disability", "death"]
GroupDim = Literal["product", "manufacturer", "dose_series", "age_group", "sex", "report_year"]


class DimensionValue(BaseModel):
    value: str = Field(description="Giá trị gửi nguyên văn vào tham số lọc.")
    label: str = Field(description="Nhãn hiển thị.")
    n_reports: int = Field(description="Số báo cáo khác nhau có giá trị này.")


# ---- trend ----


class TrendPoint(BaseModel):
    period: Literal["current", "previous"]
    recv_month: date = Field(description="Ngày đầu tháng của recvdate (ngày VAERS nhận báo cáo).")
    month_index: int = Field(
        description="Thứ tự tháng trong kỳ, từ 0; dùng để chồng hai kỳ lên nhau."
    )
    n_reports: int
    is_partial: bool = Field(
        description="Tháng chưa đủ: kỳ cắt giữa tháng hoặc dữ liệu chưa tới cuối tháng."
    )


class DateRange(BaseModel):
    start: date | None
    end: date | None


class Trend(BaseModel):
    current: DateRange
    previous: DateRange = Field(description="Kỳ liền trước, độ dài bằng kỳ hiện tại.")
    total: int = Field(description="Số báo cáo khác nhau trong kỳ hiện tại, theo bộ lọc.")
    previous_total: int
    delta: int
    delta_pct: float | None = Field(
        description="100 * delta / previous_total; null khi previous_total = 0."
    )
    all_reports: int = Field(
        description="Mẫu số: mọi báo cáo trong kỳ hiện tại, không áp bộ lọc nào ngoài ngày."
    )
    previous_all_reports: int
    series: list[TrendPoint]


class PeriodInfo(BaseModel):
    """Kỳ hiệu lực của trang: mọi biểu đồ dùng cùng khoảng recvdate này."""

    current: DateRange
    previous: DateRange
    data_min: date | None = Field(description="recvdate nhỏ nhất trong dữ liệu.")
    data_max: date | None = Field(description="recvdate lớn nhất trong dữ liệu.")


class Summary(BaseModel):
    period: DateRange
    reports: int = Field(description="Số báo cáo khác nhau trong kỳ, theo bộ lọc.")
    serious_reports: int = Field(
        description="Số báo cáo có ít nhất một cờ nghiêm trọng: nhập viện, đe dọa tính mạng, khuyết tật, tử vong."
    )
    serious_pct: float | None = Field(
        description="100 * serious_reports / reports; null khi reports = 0."
    )
    hospitalized: int
    er_visit: int
    life_threatening: int
    disability: int
    death: int


# ---- A1 ----


class SymptomFrequency(BaseModel):
    """Một ô (triệu chứng x nhà sản xuất) của A1."""

    symptom: str
    manufacturer: str
    n_reports: int = Field(
        description="Số báo cáo khác nhau có triệu chứng, trong nhóm nhà sản xuất."
    )
    denominator: int = Field(
        description="Số báo cáo khác nhau của nhà sản xuất đó trong tập đang lọc."
    )
    pct: float | None = Field(description="100 * n_reports / denominator, làm tròn 3 chữ số.")


# ---- A9 ----


class OnsetStats(BaseModel):
    symptom: str
    report_count: int = Field(
        description="Số báo cáo có triệu chứng và ngày tiêm/khởi phát hợp lệ."
    )
    min_days: int
    q1_days: float
    median_days: float
    q3_days: float
    max_days: int
    lower_whisker: int | None
    upper_whisker: int | None
    reports_0_1_day: int
    reports_2_7_days: int
    reports_8_30_days: int
    reports_over_30_days: int


class OnsetBin(BaseModel):
    day: int = Field(description="Số ngày từ tiêm đến khởi phát.")
    n_reports: int


class Onset(BaseModel):
    cohort_reports: int = Field(description="Số báo cáo trong tập đang lọc.")
    valid_onset_reports: int = Field(
        description="Trong đó số báo cáo có ngày tiêm và khởi phát hợp lệ (khởi phát không trước tiêm)."
    )
    top: list[OnsetStats] = Field(description="5 triệu chứng nhiều báo cáo nhất (có ngày hợp lệ).")
    selected: OnsetStats | None = Field(description="Thống kê của `symptom` nếu có.")
    histogram: list[OnsetBin] | None = Field(
        description="Số báo cáo theo từng ngày cho `symptom`; null khi không chọn."
    )


# ---- A10 ----


class OutcomeCell(BaseModel):
    symptom: str
    symptom_rank: int
    outcome: OutcomeName
    n_reports: int = Field(description="Số báo cáo có triệu chứng và kết cục này.")
    denominator: int = Field(
        description="Số báo cáo khác nhau có triệu chứng (trong tập đang lọc)."
    )
    pct: float | None


# ---- A11 ----


class CooccurrenceSymptom(BaseModel):
    symptom: str
    rank: int
    n_reports: int


class CooccurrenceCell(BaseModel):
    x: str
    y: str
    co_reports: int = Field(
        description="Số báo cáo có cả hai; ở đường chéo là số báo cáo có triệu chứng."
    )
    value: float | None = Field(
        description="Theo `metric`: co_reports hoặc lift (đường chéo: null khi lift)."
    )
    support: float
    p_y_given_x: float | None
    lift: float | None


class Cooccurrence(BaseModel):
    metric: Literal["count", "lift"]
    total_reports: int = Field(
        description="Mẫu số của support và lift: báo cáo trong tập đang lọc."
    )
    symptoms: list[CooccurrenceSymptom]
    cells: list[CooccurrenceCell]


# ---- A12 ----


class GroupCell(BaseModel):
    group_x: str
    group_y: str
    symptom: str
    group_reports: int = Field(description="Số báo cáo khác nhau của nhóm (mẫu số).")
    symptom_reports: int
    pct: float | None

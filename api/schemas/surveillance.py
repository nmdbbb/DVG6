from datetime import date
from typing import Literal

from pydantic import BaseModel

from api.schemas.explore import DateRange
from api.schemas.uc8 import UC8Flag
from api.services.query import Outcome

GroupBy = Literal[
    "age_group",
    "sex",
    "manufacturer",
    "product",
    "state_code",
    "vaccine_type",
    "dose_series",
    "lot",
]


class ReportBucket(BaseModel):
    start: date
    end: date
    reports: int | None
    partial: bool


class Frequency(BaseModel):
    symptom: str
    current: int
    previous: int | None


class OutcomeCount(BaseModel):
    outcome: Outcome
    reports: int


class Surveillance(BaseModel):
    current: DateRange
    previous: DateRange | None
    data_min: date | None
    data_max: date | None
    reports: int
    previous_reports: int | None
    previous_serious: int | None
    serious: int
    months: list[ReportBucket]
    weeks: list[ReportBucket]
    frequency: list[Frequency]
    outcomes: list[OutcomeCount]


ComparisonGroup = Literal["age_group", "sex"]


class ComparisonRow(BaseModel):
    value: str
    current_reports: int
    previous_reports: int
    current_serious: int
    previous_serious: int


class OverviewComparison(BaseModel):
    current: DateRange
    previous: DateRange | None
    groups: list[ComparisonRow]


class GroupCount(BaseModel):
    value: str
    reports: int
    denominator: int


class Report(BaseModel):
    report_key: int
    recvdate: date
    age_group: str
    sex: str
    age_yrs: float | None
    numdays: int | None
    outcomes: list[Outcome]
    uc8_flags: list[UC8Flag] | None = None
    symptoms: list[str]
    vaccines: list[str]


class ReportPage(BaseModel):
    current: DateRange
    total: int
    rows: list[Report]


class VaccineRecord(BaseModel):
    type: str | None
    product: str | None
    manufacturer: str | None
    lot: str | None
    dose: str | None
    route: str | None
    site: str | None


class ReportDetail(BaseModel):
    report_key: int
    source_id: str
    vax_date: date | None
    onset_date: date | None
    hospdays: int | None
    narrative: str | None
    lab_data: str | None
    recovery_code: str | None
    has_source_report: bool
    vaccines: list[VaccineRecord]

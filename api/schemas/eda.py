from typing import Literal

from pydantic import BaseModel

from api.schemas.explore import DateRange

Eda = Literal["A0", "A1", "A9", "A10", "A11", "A12"]
EdaGroup = Literal["age_group", "sex", "manufacturer", "product", "dose_series", "report_year"]


class EdaMeasure(BaseModel):
    key: str
    current: int
    current_total: int
    previous: int
    previous_total: int
    psi: float | None = None
    pair: tuple[str, str] | None = None


class EdaSection(BaseModel):
    key: str
    rows: list[EdaMeasure]
    psi: float | None = None


class EdaSplit(BaseModel):
    symptom: str
    manufacturer: str
    reports: int


class EdaComparison(BaseModel):
    current: DateRange
    previous: DateRange | None
    current_reports: int
    previous_reports: int | None
    sections: list[EdaSection]
    split: list[EdaSplit]

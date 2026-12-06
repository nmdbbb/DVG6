from datetime import date
from typing import Literal

from pydantic import BaseModel

from api.schemas.explore import DateRange
from api.services.query import Outcome

Dimension = Literal["state_code", "vaccine_type", "dose_series", "lot"]


class OutcomeEvidence(BaseModel):
    outcome: Outcome
    reports: int


class EvidenceWeek(BaseModel):
    start: date
    end: date
    reports: int


class CohortEvidence(BaseModel):
    reports: int
    weeks: list[EvidenceWeek]
    outcomes: list[OutcomeEvidence]


class OutcomeStratum(BaseModel):
    severity: Literal["serious", "other"]
    reports: int
    recovered: int
    not_recovered: int
    recovery_unknown: int
    hospitalized: int
    death: int


class MissingField(BaseModel):
    field: str
    missing: int


class ClinicalProfile(BaseModel):
    period: DateRange
    reports: int
    median_onset: float | None
    strata: list[OutcomeStratum]
    missing: list[MissingField]


class MatrixCell(BaseModel):
    product: str
    symptom: str
    reports: int
    denominator: int


class ReviewIndicators(BaseModel):
    active: int
    marked: int | None
    new: int | None

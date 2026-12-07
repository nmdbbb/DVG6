from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, StringConstraints

SignalId = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]


SignalMethod = Literal["temporal", "disproportionality"]
SignalStatus = Literal["new", "reviewing", "follow_up", "closed"]


class SignalPeriod(BaseModel):
    start: date
    end: date


class SignalRule(BaseModel):
    version: str
    min_observed: int
    min_reference: int
    min_increase: int
    min_ratio: float


class SignalEvidence(BaseModel):
    id: SignalId
    symptom: str
    current: SignalPeriod
    reference: SignalPeriod
    observed: int
    reference_count: int
    rule: SignalRule
    method: SignalMethod = "temporal"
    product: str | None = None
    observed_total: int | None = None
    reference_total: int | None = None
    ror: float | None = None
    ror_low: float | None = None
    ror_high: float | None = None
    prr: float | None = None
    status: SignalStatus = "new"


class SignalList(BaseModel):
    current: SignalPeriod | None
    reference: SignalPeriod | None
    covered: bool
    rule: SignalRule
    total: int
    signals: list[SignalEvidence]
    reason: str | None = None
    new_total: int | None = None

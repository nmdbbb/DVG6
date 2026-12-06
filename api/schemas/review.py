from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, Field, StringConstraints, model_validator

from api.schemas.doctor_analytics import CohortEvidence
from api.schemas.signals import SignalEvidence, SignalId, SignalMethod
from api.schemas.symptom_clusters import ClusterId
from api.schemas.uc8 import UC8Version
from api.services.query import Outcome, Recovery, Severity

OnsetBand = Literal["0", "1", "2", "3-4", "5-7", "8-14", "15-30", "31+"]
ReviewStatus = Literal["new", "reviewing", "follow_up", "closed"]
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=180)]
Term = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]


class ReviewScope(BaseModel):
    recv_from: date
    recv_to: date
    manufacturer: str | None = Field(None, max_length=100)
    product: str | None = Field(None, max_length=200)
    age_group: str | None = Field(None, max_length=20)
    sex: str | None = Field(None, max_length=40)
    symptom: Term | None = None
    outcome: Outcome | None = None
    vaccine_type: str | None = Field(None, max_length=20)
    dose_series: str | None = Field(None, max_length=40)
    lot: str | None = Field(None, max_length=100)
    state_code: str | None = Field(None, max_length=12)
    severity: Severity | None = None
    recovery: Recovery | None = None
    exclude_product: str | None = Field(None, max_length=200)
    co_symptom: Term | None = None
    onset_band: OnsetBand | None = None
    cluster_id: ClusterId | None = None
    uc8_version: UC8Version | None = None

    @model_validator(mode="after")
    def validate_scope(self):
        if not date(1900, 1, 1) <= self.recv_from <= self.recv_to <= date(2100, 12, 31):
            raise ValueError("Khoảng ngày nhận báo cáo không hợp lệ.")
        if self.product and self.exclude_product:
            raise ValueError("Chọn một sản phẩm hoặc nhóm sản phẩm đối chiếu.")
        if self.co_symptom and (not self.symptom or self.co_symptom == self.symptom):
            raise ValueError("Cần hai biến cố khác nhau để lọc đồng báo cáo.")
        if self.cluster_id and self.uc8_version:
            raise ValueError("Chọn phạm vi từ một nguồn rà soát.")
        return self


class BandCount(BaseModel):
    band: OnsetBand
    reports: int


class CoReportCount(BaseModel):
    symptom: str
    reports: int


class ReviewInsights(BaseModel):
    reports: int
    valid_onset_reports: int
    onset: list[BandCount]
    co_reports: list[CoReportCount]


class ReviewDraft(BaseModel):
    title: Title
    note: str = Field("", max_length=10_000)
    status: ReviewStatus = "new"


class ReviewRecord(ReviewDraft):
    id: UUID
    scope: ReviewScope
    report_keys: list[Annotated[int, Field(gt=0, le=2**53 - 1)]] = Field(
        default_factory=list, max_length=100
    )


class ReviewCreate(ReviewRecord):
    signal_id: SignalId | None = None
    signal_method: SignalMethod = "temporal"


class ReviewUpdate(ReviewDraft):
    id: UUID
    revision: int = Field(ge=1)


class Review(ReviewRecord):
    signal: SignalEvidence | None = None
    evidence: CohortEvidence | None = None
    revision: int
    reports: int
    warehouse_version: str
    warehouse_as_of: datetime | None
    updated_at: datetime

from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

ClusterId = Annotated[
    str, StringConstraints(pattern=r"^[0-9a-f]{16}-(?:[1-9][0-9]{0,4}|unassigned|insufficient)$")
]


class ClusterPeriod(BaseModel):
    start: date
    end: date
    reports: int


class ClusterTerm(BaseModel):
    term: str
    reports: int
    sample_reports: int


class SymptomCluster(BaseModel):
    id: ClusterId
    number: int
    reports: int
    previous_reports: int | None
    terms: list[ClusterTerm]


class ClusterGroup(BaseModel):
    label: str
    reports: int


class ClusterDetail(BaseModel):
    id: ClusterId
    age_groups: list[ClusterGroup]
    manufacturers: list[ClusterGroup]


class ClusterPoint(BaseModel):
    number: int
    x: float
    y: float


class SymptomClusterPage(BaseModel):
    version: str
    representation: str
    population: int
    pilot: ClusterPeriod
    current: ClusterPeriod
    previous: ClusterPeriod | None
    clusters: list[SymptomCluster]
    points: list[ClusterPoint]
    detail: ClusterDetail | None = None


ClusterVersion = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{16}$")]
SymptomTerm = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class ClusterPredictionRequest(BaseModel):
    terms: list[SymptomTerm] = Field(min_length=1, max_length=100)


class ClusterWorkerRequest(ClusterPredictionRequest):
    version: ClusterVersion


class ClusterPrediction(BaseModel):
    version: ClusterVersion
    status: Literal["assigned", "unassigned", "insufficient_terms"]
    cluster_id: ClusterId | None = None
    cluster_number: int | None = Field(default=None, ge=1, le=99_999)
    membership_strength: float | None = Field(default=None, ge=0, le=1)
    matched_terms: list[str]
    ignored_terms: list[str]

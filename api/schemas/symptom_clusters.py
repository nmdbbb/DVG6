from datetime import date
from typing import Annotated

from pydantic import BaseModel, StringConstraints

ClusterId = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{16}-(?:[1-9][0-9]{0,4}|unassigned|insufficient)$")]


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

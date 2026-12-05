from typing import Literal

from pydantic import BaseModel, Field

from api.schemas.explore import DateRange

ExtraEda = Literal["A2", "A3", "A4", "A5", "A6", "A7", "A8", "noise"]
Values = list[int | float | None]


class EdaMetricColumn(BaseModel):
    label: str
    unit: Literal["number", "count", "percent", "years", "probability"] = "number"
    compare: bool = True


class MetricRow(BaseModel):
    labels: list[str]
    current: Values | None
    previous: Values | None = None
    report_key: int | None = None
    current_visible: bool = True


class MetricTable(BaseModel):
    title: str
    headers: list[str]
    columns: list[EdaMetricColumn]
    rows: list[MetricRow]
    note: str | None = None
    heat: bool = False
    comparison: bool = True


class LineTree(BaseModel):
    labels: list[str]
    lines: list[list[tuple[float, float]]]


class EdaMap(BaseModel):
    name: str
    width: int
    height: int
    current: Values
    previous: Values | None = None
    unit: Literal["number", "percent"] = "number"


class ScoreHistogram(BaseModel):
    title: str
    bins: list[str]
    current: list[int]
    previous: list[int] | None = None


class ExtraAnalysis(BaseModel):
    current: DateRange
    previous: DateRange | None
    current_reports: int
    previous_reports: int | None
    features: list[str] = Field(default_factory=list)
    tables: list[MetricTable] = Field(default_factory=list)
    trees: dict[str, LineTree] = Field(default_factory=dict)
    maps: list[EdaMap] = Field(default_factory=list)
    histograms: list[ScoreHistogram] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)

from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

UC8Version = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{16}$")]
UC8Flag = Literal["HOSPITAL", "L_THREAT", "DISABLE", "DIED", "X_STAY", "BIRTH_DEFECT"]
UC8Group = Literal["age_group", "sex", "manufacturer"]


class UC8Count(BaseModel):
    reports: int
    serious: int


class UC8GroupCount(UC8Count):
    label: str


class UC8FlagCount(BaseModel):
    flag: UC8Flag
    reports: int


class UC8Confusion(BaseModel):
    tp: int
    fp: int
    fn: int
    tn: int


class UC8Test(UC8Count):
    first_received: date
    last_received: date
    prevalence: float
    average_precision: float
    roc_auc: float
    precision: float
    recall: float
    f1: float
    confusion_matrix: UC8Confusion


class UC8OddsRatio(BaseModel):
    feature: str
    category: str
    reference: str
    train_reports: int
    train_positive: int
    odds_ratio: float
    ci95_low: float
    ci95_high: float


class UC8Overview(UC8Count):
    version: UC8Version
    start: date
    end: date
    source_start: date
    source_end: date
    threshold: float
    groups: dict[UC8Group, list[UC8GroupCount]]
    flags: list[UC8FlagCount]
    odds_ratios: list[UC8OddsRatio]
    train_reports: int
    validation_reports: int
    test: UC8Test
    filtered_test: UC8Confusion


UC8Feature = Literal["age_group", "sex", "manufacturer", "dose", "onset_group", "symptom_group"]


class UC8Window(BaseModel):
    start: date
    end: date
    reports: int


class UC8Month(BaseModel):
    month: date
    reports: int
    observed: int
    predicted: int
    test_reports: int
    test_precision: float | None
    test_recall: float | None
    test_ap: float | None
    test_brier: float | None


class UC8LevelCount(BaseModel):
    label: str
    baseline: int
    current: int


class UC8Shift(BaseModel):
    feature: UC8Feature
    divergence: float | None
    levels: list[UC8LevelCount]


class UC8Monitoring(BaseModel):
    version: UC8Version
    threshold: float
    baseline: UC8Window
    current: UC8Window
    test: UC8Window
    months: list[UC8Month]
    shifts: list[UC8Shift]


class UC8Contributor(BaseModel):
    report_key: int
    received: date
    flags: list[UC8Flag]
    score: float
    predicted: bool


class UC8ContributorPage(BaseModel):
    total: int
    reports: list[UC8Contributor]


UC8Category = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]


class UC8PredictionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    age_group: UC8Category = "UNKNOWN"
    sex: UC8Category = "UNKNOWN"
    manufacturer: UC8Category
    dose: UC8Category = "UNKNOWN"
    onset_days: int | None = Field(
        default=None,
        ge=0,
        description="Số ngày từ tiêm đến khởi phát. Bỏ trống khi chưa rõ.",
    )
    symptom_count: int = Field(
        ge=0,
        description="Số thuật ngữ MedDRA còn lại sau khi lọc các thuật ngữ nêu trực tiếp kết cục.",
    )


class UC8WorkerRequest(UC8PredictionRequest):
    version: UC8Version


class UC8Prediction(BaseModel):
    version: UC8Version
    target: Literal["recorded_serious_outcome_flag"] = "recorded_serious_outcome_flag"
    score: float = Field(ge=0, le=1)
    threshold: float = Field(ge=0, le=1)
    predicted_serious_flag: bool

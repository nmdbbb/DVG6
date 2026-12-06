from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, StringConstraints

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

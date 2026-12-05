from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

Symptom = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Stage = Annotated[list[Symptom], Field(min_length=1, max_length=16)]


class CraftRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    age: float | None = Field(default=None, ge=0, le=120)
    sex: Literal["F", "M", "U"] = "U"
    vaccine: Literal["Pfizer-BioNTech", "Moderna", "Janssen"]
    dose: int | None = Field(default=None, ge=1, le=20)
    observed: list[Stage] = Field(min_length=1, max_length=8)


class CraftPrediction(BaseModel):
    model: str
    predictions: list[str]

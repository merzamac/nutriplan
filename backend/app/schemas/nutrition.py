"""Tipos base compartidos entre los esquemas de plan y verificacion."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

PlanStatus = Literal["optimal", "infeasible", "time_limit", "error"]
PLAN_ID_PATTERN = r"^plan_[a-f0-9]{12}$"


class NutritionTotals(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    energy_kcal: float = Field(ge=0)
    protein_g: float = Field(ge=0)
    carbs_g: float = Field(ge=0)
    fat_g: float = Field(ge=0)

"""Contratos del plan semanal generado por el optimizador (Fase 3)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.food import MealSlot
from app.schemas.profile import REQUEST_ID_PATTERN, NutritionProfile

PlanStatus = Literal["optimal", "infeasible", "time_limit", "error"]
PLAN_ID_PATTERN = r"^plan_[a-f0-9]{12}$"

DAY_LABELS: tuple[str, ...] = (
    "lunes",
    "martes",
    "miercoles",
    "jueves",
    "viernes",
    "sabado",
    "domingo",
)

SLOTS: tuple[MealSlot, ...] = ("desayuno", "almuerzo", "cena", "merienda")


class NutritionTotals(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    energy_kcal: float = Field(ge=0)
    protein_g: float = Field(ge=0)
    carbs_g: float = Field(ge=0)
    fat_g: float = Field(ge=0)


class PlanItem(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    food_id: str
    name: str
    grams: float = Field(gt=0)
    nutrition: NutritionTotals


class MealPlan(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    slot: MealSlot
    items: list[PlanItem] = Field(default_factory=list)
    totals: NutritionTotals


class DayPlan(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    day_index: int = Field(ge=0, le=6)
    label: str
    meals: list[MealPlan]
    totals: NutritionTotals

    @model_validator(mode="after")
    def check_meals(self) -> DayPlan:
        if len({meal.slot for meal in self.meals}) != len(self.meals):
            raise ValueError("meal_slots repetidos en el dia")
        return self


class SolverMetadata(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    status: PlanStatus
    solver_name: str
    termination_condition: str | None = None
    objective_value: float | None = None
    solve_time_sec: float = Field(ge=0)
    time_limit_sec: int = Field(ge=1)
    has_solution: bool = False
    message: str | None = Field(default=None, max_length=500)


class WeeklyPlan(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str = Field(pattern=PLAN_ID_PATTERN)
    request_id: str | None = Field(default=None, pattern=REQUEST_ID_PATTERN)
    created_at: datetime
    profile: NutritionProfile
    days: list[DayPlan] = Field(default_factory=list)
    weekly_totals: NutritionTotals
    daily_average: NutritionTotals
    solver: SolverMetadata
    warnings: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def check_days(self) -> WeeklyPlan:
        if self.solver.has_solution and len(self.days) != 7:
            raise ValueError("un plan con solucion debe tener siete dias")
        if not self.solver.has_solution and self.days:
            raise ValueError("un plan sin solucion no debe contener dias")
        return self


class GeneratePlanRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    request_id: str | None = Field(default=None, pattern=REQUEST_ID_PATTERN)
    profile: NutritionProfile | None = None

    @model_validator(mode="after")
    def check_source(self) -> GeneratePlanRequest:
        if (self.request_id is None) == (self.profile is None):
            raise ValueError("indica exactamente uno: request_id o profile")
        return self

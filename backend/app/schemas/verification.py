"""Contratos del modulo de verificacion independiente (Fase 4)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.nutrition import PLAN_ID_PATTERN, NutritionTotals, PlanStatus

VerificationStatus = Literal["PASS", "FAIL"]
RuleStatus = Literal["PASS", "FAIL", "SKIPPED"]
VerificationOutcome = Literal[
    "verified_pass",
    "verified_fail",
    "infeasible_proven",
    "time_limit_no_solution",
    "solver_error",
    "inconsistent_no_solution",
]
VERIFICATION_ID_PATTERN = r"^ver_[a-f0-9]{12}$"


class RuleCheckResult(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    rule: str = Field(min_length=1, max_length=64)
    status: RuleStatus
    message: str = Field(min_length=1, max_length=400)
    violations: list[str] = Field(default_factory=list)


class DayNutritionAudit(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    day_index: int = Field(ge=0, le=6)
    label: str
    declared: NutritionTotals
    recalculated: NutritionTotals
    energy_within_target: bool
    macros_within_target: bool


class VerificationReport(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str = Field(pattern=VERIFICATION_ID_PATTERN)
    plan_id: str = Field(pattern=PLAN_ID_PATTERN)
    verified_at: datetime
    overall_status: VerificationStatus
    outcome: VerificationOutcome
    solver_status: PlanStatus
    passed_rules: int = Field(ge=0)
    failed_rules: int = Field(ge=0)
    skipped_rules: int = Field(ge=0)
    checks: list[RuleCheckResult]
    daily_audit: list[DayNutritionAudit] = Field(default_factory=list)
    recalculated_weekly_totals: NutritionTotals
    recalculated_daily_average: NutritionTotals
    warnings: list[str] = Field(default_factory=list)

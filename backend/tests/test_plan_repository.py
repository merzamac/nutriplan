from datetime import UTC, datetime
from pathlib import Path

import pytest

from app.repositories.plan_repository import JsonPlanRepository
from app.schemas.plan import (
    NutritionTotals,
    SolverMetadata,
    WeeklyPlan,
)
from app.schemas.profile import LLMProfileDraft


def zero_totals() -> NutritionTotals:
    return NutritionTotals(energy_kcal=0, protein_g=0, carbs_g=0, fat_g=0)


def build_plan(
    plan_id: str = "plan_0123456789ab",
    request_id: str | None = None,
    created_at: datetime | None = None,
) -> WeeklyPlan:
    return WeeklyPlan(
        id=plan_id,
        request_id=request_id,
        created_at=created_at or datetime.now(UTC),
        profile=LLMProfileDraft(target_kcal=2000).to_profile(),
        days=[],
        weekly_totals=zero_totals(),
        daily_average=zero_totals(),
        solver=SolverMetadata(
            status="infeasible",
            solver_name="appsi_highs",
            termination_condition="infeasible",
            solve_time_sec=0.01,
            time_limit_sec=10,
            has_solution=False,
            message="prueba",
        ),
        warnings=["advertencia"],
    )


def test_guardar_y_recuperar_plan(tmp_path: Path) -> None:
    repository = JsonPlanRepository(tmp_path)
    plan = build_plan()
    repository.save(plan)
    recovered = repository.get(plan.id)
    assert recovered is not None
    assert recovered.id == plan.id
    assert recovered.profile == plan.profile
    assert recovered.warnings == ["advertencia"]


def test_listado_ordenado_y_filtrado_por_solicitud(tmp_path: Path) -> None:
    repository = JsonPlanRepository(tmp_path)
    first = build_plan("plan_000000000001", "req_000000000001")
    second = build_plan(
        "plan_000000000002",
        "req_000000000002",
        datetime(2030, 1, 1, tzinfo=UTC),
    )
    repository.save(first)
    repository.save(second)

    assert [plan.id for plan in repository.list()] == [second.id, first.id]
    filtered = repository.list(request_id="req_000000000001")
    assert [plan.id for plan in filtered] == [first.id]


def test_plan_inexistente_devuelve_none(tmp_path: Path) -> None:
    repository = JsonPlanRepository(tmp_path)
    assert repository.get("plan_ffffffffffff") is None
    assert repository.get("../secreto") is None


def test_id_invalido_no_escapa_del_directorio(tmp_path: Path) -> None:
    repository = JsonPlanRepository(tmp_path)
    bad = build_plan().model_copy(update={"id": "../../secreto"})
    with pytest.raises(ValueError):
        repository.save(bad)

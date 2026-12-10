from collections import Counter
from types import SimpleNamespace

import pyomo.environ as pyo
import pytest

from app.core.config import settings
from app.optimizer.weekly import OptimizationError, WeeklyPlanOptimizer
from app.repositories.food_repository import JsonFoodRepository, matches_term
from app.schemas.profile import (
    FrequencyLimit,
    LLMProfileDraft,
    NutritionConstraints,
    NutritionProfile,
    PreferredRule,
)

_REPOSITORY: JsonFoodRepository | None = None


class _FakeTermination:
    def __init__(self, name: str) -> None:
        self.name = name


class _FakeLoader:
    def load_vars(self) -> None:
        return None


class _FakeResults:
    def __init__(self, termination: str, objective: float | None) -> None:
        self.termination_condition = _FakeTermination(termination)
        self.best_feasible_objective = objective
        self.solution_loader = _FakeLoader()


class _FakeHighs:
    def __init__(self) -> None:
        self.config = SimpleNamespace(time_limit=None, mip_gap=None, load_solution=None)

    def solve(self, model: object) -> _FakeResults:
        return _FakeResults("maxTimeLimit", 123.4)


class _FailingHighs:
    def __init__(self) -> None:
        self.config = SimpleNamespace(time_limit=None, mip_gap=None, load_solution=None)

    def solve(self, model: object) -> _FakeResults:
        raise RuntimeError("fallo simulado")


def repository() -> JsonFoodRepository:
    global _REPOSITORY
    if _REPOSITORY is None:
        _REPOSITORY = JsonFoodRepository(settings.catalog_path)
    return _REPOSITORY


def fast_optimizer(repetitions: int = 7) -> WeeklyPlanOptimizer:
    return WeeklyPlanOptimizer(
        repository(),
        time_limit_sec=10,
        mip_gap=0.05,
        max_repetitions_per_food=repetitions,
        min_items_per_meal=1,
        max_items_per_meal=4,
    )


def test_plan_factible_cumple_restricciones() -> None:
    profile = LLMProfileDraft(
        target_kcal=2000, protein_g=100, carbs_g=250, fat_g=67
    ).to_profile()
    plan = fast_optimizer().generate(profile)

    assert plan.solver.has_solution is True
    assert plan.solver.status in {"optimal", "time_limit"}
    assert len(plan.days) == 7

    counts: Counter[str] = Counter()
    for day in plan.days:
        assert 1900 - 5 <= day.totals.energy_kcal <= 2100 + 5
        assert abs(day.totals.protein_g - 100) <= 10.5
        assert abs(day.totals.carbs_g - 250) <= 25.5
        assert abs(day.totals.fat_g - 67) <= 7.2
        day_ids = [item.food_id for meal in day.meals for item in meal.items]
        assert len(day_ids) == len(set(day_ids))
        counts.update(day_ids)

        for meal in day.meals:
            assert 1 <= len(meal.items) <= 4
            for item in meal.items:
                food = repository().get(item.food_id)
                assert food is not None
                assert item.grams >= food.portion_bounds_g.min_g - 0.05
                assert item.grams <= food.portion_bounds_g.max_g + 0.05
                assert meal.slot in food.meal_slots

    assert max(counts.values()) <= 7


def test_plan_infactible_por_macros_incompatibles() -> None:
    profile = LLMProfileDraft(
        target_kcal=2000, protein_g=400, carbs_g=225, fat_g=44
    ).to_profile()
    plan = fast_optimizer().generate(profile)
    assert plan.solver.status == "infeasible"
    assert plan.solver.has_solution is False
    assert plan.days == []


def test_exclusiones_se_respetan() -> None:
    base = LLMProfileDraft(target_kcal=2000).to_profile()
    profile = NutritionProfile(
        targets=base.targets,
        constraints=NutritionConstraints(
            excluded_categories=["pescado"],
            excluded_foods=["pollo"],
            excluded_tags=["alto-en-grasa"],
        ),
        signals=base.signals,
    )
    plan = fast_optimizer().generate(profile)
    assert plan.solver.has_solution is True
    for day in plan.days:
        for meal in day.meals:
            for item in meal.items:
                food = repository().get(item.food_id)
                assert food is not None
                assert food.category != "pescado"
                assert "pollo" not in item.name.lower()
                assert "alto-en-grasa" not in food.tags


def test_perfil_sin_kcal_no_se_puede_optimizar() -> None:
    profile = LLMProfileDraft(protein_g=100).to_profile()
    with pytest.raises(OptimizationError):
        fast_optimizer().generate(profile)


def test_limites_de_frecuencia_se_respetan() -> None:
    base = LLMProfileDraft(target_kcal=2000).to_profile()
    profile = NutritionProfile(
        targets=base.targets,
        constraints=NutritionConstraints(
            frequency_limits=[FrequencyLimit(target="lentejas", kind="food", max_per_week=1)]
        ),
        signals=base.signals,
    )
    plan = fast_optimizer().generate(profile)
    assert plan.solver.has_solution is True
    occurrences = sum(
        1
        for day in plan.days
        for meal in day.meals
        for item in meal.items
        if matches_term("lentejas", item.name)
    )
    assert occurrences <= 1


def test_preferencia_inexistente_emite_advertencia() -> None:
    base = LLMProfileDraft(target_kcal=2000).to_profile()
    profile = NutritionProfile(
        targets=base.targets,
        constraints=NutritionConstraints(
            preferred_items=[PreferredRule(item="caviar-beluga-inexistente")]
        ),
        signals=base.signals,
    )
    plan = fast_optimizer().generate(profile)
    assert plan.solver.has_solution is True
    assert any("caviar-beluga-inexistente" in warning for warning in plan.warnings)


def test_configuracion_invalida_lanza_error() -> None:
    with pytest.raises(OptimizationError):
        WeeklyPlanOptimizer(repository(), min_items_per_meal=4, max_items_per_meal=2)
    with pytest.raises(OptimizationError):
        WeeklyPlanOptimizer(repository(), solver_name="cbc")
    with pytest.raises(OptimizationError):
        WeeklyPlanOptimizer(repository(), solver_name="highs")
    with pytest.raises(OptimizationError):
        WeeklyPlanOptimizer(repository(), processed_penalty=-1)


def test_time_limit_con_incumbente_reporta_solucion(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("app.optimizer.weekly.Highs", _FakeHighs)
    outcome = fast_optimizer()._solve(pyo.ConcreteModel())
    assert outcome.status == "time_limit"
    assert outcome.termination_condition == "maxtimelimit"
    assert outcome.has_solution is True
    assert outcome.objective_value == 123.4
    assert outcome.message is not None
    assert "solucion factible" in outcome.message


def test_error_del_solver_se_reporta_como_estado_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("app.optimizer.weekly.Highs", _FailingHighs)
    outcome = fast_optimizer()._solve(pyo.ConcreteModel())
    assert outcome.status == "error"
    assert outcome.has_solution is False
    assert outcome.message is not None
    assert "fallo simulado" in outcome.message


def test_penalizacion_fuerte_evita_alimentos_procesados() -> None:
    profile = LLMProfileDraft(
        target_kcal=2000, protein_g=100, carbs_g=250, fat_g=67
    ).to_profile()
    optimizer = WeeklyPlanOptimizer(
        repository(),
        time_limit_sec=15,
        mip_gap=0.05,
        max_repetitions_per_food=4,
        min_items_per_meal=2,
        max_items_per_meal=4,
        processed_penalty=5.0,
    )
    plan = optimizer.generate(profile)
    assert plan.solver.has_solution is True
    for day in plan.days:
        for meal in day.meals:
            for item in meal.items:
                food = repository().get(item.food_id)
                assert food is not None
                assert food.preparation_state not in {"procesado", "enlatado"}
                assert food.category != "preparacion"

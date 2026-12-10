from __future__ import annotations

import ast
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest

from app.core.config import settings
from app.optimizer.weekly import WeeklyPlanOptimizer
from app.repositories.food_repository import JsonFoodRepository
from app.repositories.request_repository import JsonRequestRepository
from app.schemas.food import FoodItem
from app.schemas.nutrition import NutritionTotals
from app.schemas.plan import DayPlan, PlanItem, SolverMetadata, WeeklyPlan
from app.schemas.profile import (
    DietRequestDocument,
    FrequencyLimit,
    GroundingReport,
    LLMAudit,
    LLMProfileDraft,
    NutritionConstraints,
    NutritionProfile,
    PreferredRule,
    ProfileValidationReport,
    RequestStatus,
)
from app.verifier.audit import PlanVerifier

_REPOSITORY: JsonFoodRepository | None = None

FORBIDDEN_IMPORT_PREFIXES = (
    "pyomo",
    "highspy",
    "app.optimizer",
    "app.interpreter",
    "google",
    "httpx",
)


def repository() -> JsonFoodRepository:
    global _REPOSITORY
    if _REPOSITORY is None:
        _REPOSITORY = JsonFoodRepository(settings.catalog_path)
    return _REPOSITORY


def make_verifier(
    *,
    max_repetitions_per_food: int = 7,
    min_items_per_meal: int = 1,
    max_items_per_meal: int = 4,
) -> PlanVerifier:
    return PlanVerifier(
        repository(),
        max_repetitions_per_food=max_repetitions_per_food,
        min_items_per_meal=min_items_per_meal,
        max_items_per_meal=max_items_per_meal,
    )


def _item_from_food(food: FoodItem, grams: float) -> PlanItem:
    factor = grams / 100.0
    per_100 = food.nutrition_per_100g
    return PlanItem(
        food_id=food.id,
        name=food.name,
        grams=grams,
        nutrition=NutritionTotals(
            energy_kcal=round(per_100.energy_kcal * factor, 2),
            protein_g=round(per_100.protein_g * factor, 2),
            carbs_g=round(per_100.carbs_g * factor, 2),
            fat_g=round(per_100.fat_g * factor, 2),
        ),
    )


def _sum_nutrition(items: list[NutritionTotals]) -> NutritionTotals:
    return NutritionTotals(
        energy_kcal=round(sum(item.energy_kcal for item in items), 2),
        protein_g=round(sum(item.protein_g for item in items), 2),
        carbs_g=round(sum(item.carbs_g for item in items), 2),
        fat_g=round(sum(item.fat_g for item in items), 2),
    )


def _rebuild_plan_totals(plan: WeeklyPlan) -> WeeklyPlan:
    days: list[DayPlan] = []
    for day in plan.days:
        meals = [
            meal.model_copy(
                update={"totals": _sum_nutrition([item.nutrition for item in meal.items])}
            )
            for meal in day.meals
        ]
        days.append(
            day.model_copy(
                update={
                    "meals": meals,
                    "totals": _sum_nutrition([meal.totals for meal in meals]),
                }
            )
        )
    weekly = _sum_nutrition([day.totals for day in days])
    average = NutritionTotals(
        energy_kcal=round(weekly.energy_kcal / len(days), 2),
        protein_g=round(weekly.protein_g / len(days), 2),
        carbs_g=round(weekly.carbs_g / len(days), 2),
        fat_g=round(weekly.fat_g / len(days), 2),
    )
    return plan.model_copy(
        update={"days": days, "weekly_totals": weekly, "daily_average": average}
    )


def _rule_status(plan: WeeklyPlan, rule_name: str) -> str:
    report = make_verifier().verify(plan)
    match = next(check for check in report.checks if check.rule == rule_name)
    return match.status


@pytest.fixture(scope="module")
def valid_macro_plan() -> WeeklyPlan:
    profile = LLMProfileDraft(
        target_kcal=2000, protein_g=100, carbs_g=250, fat_g=67
    ).to_profile()
    optimizer = WeeklyPlanOptimizer(
        repository(),
        time_limit_sec=10,
        mip_gap=0.05,
        max_repetitions_per_food=7,
        min_items_per_meal=1,
        max_items_per_meal=4,
    )
    return optimizer.generate(profile)


@pytest.fixture(scope="module")
def valid_radm_plan() -> WeeklyPlan:
    profile = LLMProfileDraft(target_kcal=2000).to_profile()
    optimizer = WeeklyPlanOptimizer(
        repository(),
        time_limit_sec=10,
        mip_gap=0.05,
        max_repetitions_per_food=7,
        min_items_per_meal=1,
        max_items_per_meal=4,
    )
    return optimizer.generate(profile)


def test_verificador_no_importa_optimizador_ni_llm() -> None:
    verifier_dir = Path(__file__).resolve().parents[1] / "app" / "verifier"
    py_files = list(verifier_dir.glob("*.py"))
    assert py_files
    for file_path in py_files:
        tree = ast.parse(file_path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert not alias.name.startswith(FORBIDDEN_IMPORT_PREFIXES), alias.name
            elif isinstance(node, ast.ImportFrom) and node.module is not None:
                assert not node.module.startswith(FORBIDDEN_IMPORT_PREFIXES), node.module


def test_verificador_importa_sin_dependencias_prohibidas_en_subproceso() -> None:
    code = """
import sys

class Block:
    def find_spec(self, name, path=None, target=None):
        blocked = {"pyomo", "highspy", "google", "httpx", "openai"}
        if name in blocked or any(name.startswith(item + ".") for item in blocked):
            raise ImportError("bloqueado: " + name)
        return None

sys.meta_path.insert(0, Block())
import app.verifier.audit
"""
    backend_dir = Path(__file__).resolve().parents[1]
    result = subprocess.run(
        [sys.executable, "-c", code],
        cwd=backend_dir,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_plan_optimo_con_macros_pasa_verificacion(valid_macro_plan: WeeklyPlan) -> None:
    report = make_verifier().verify(valid_macro_plan)
    assert report.overall_status == "PASS"
    assert report.outcome == "verified_pass"
    assert report.failed_rules == 0
    assert len(report.daily_audit) == 7
    assert all(day.energy_within_target and day.macros_within_target for day in report.daily_audit)


def test_plan_optimo_solo_kcal_cumple_radm_y_pasa(valid_radm_plan: WeeklyPlan) -> None:
    report = make_verifier().verify(valid_radm_plan)
    assert report.overall_status == "PASS"
    assert report.outcome == "verified_pass"
    assert report.failed_rules == 0


def test_detecta_alteracion_de_porcion_fuera_de_rango(
    valid_macro_plan: WeeklyPlan,
) -> None:
    day0 = valid_macro_plan.days[0]
    meal0 = day0.meals[0]
    target_item = meal0.items[0]
    food = repository().get(target_item.food_id)
    assert food is not None
    bad_item = _item_from_food(food, food.portion_bounds_g.max_g + 50.0)
    bad_meal = meal0.model_copy(update={"items": [bad_item, *meal0.items[1:]]})
    bad_day = day0.model_copy(update={"meals": [bad_meal, *day0.meals[1:]]})
    tampered = _rebuild_plan_totals(
        valid_macro_plan.model_copy(update={"days": [bad_day, *valid_macro_plan.days[1:]]})
    )

    report = make_verifier().verify(tampered)
    assert report.overall_status == "FAIL"
    assert report.outcome == "verified_fail"
    failed = {check.rule for check in report.checks if check.status == "FAIL"}
    assert "portion_bounds" in failed


def test_detecta_desvio_calorico(valid_macro_plan: WeeklyPlan) -> None:
    high_kcal_food = max(
        repository().list(limit=None),
        key=lambda food: food.nutrition_per_100g.energy_kcal,
    )
    day0 = valid_macro_plan.days[0]
    meal0 = day0.meals[0]
    extra = _item_from_food(high_kcal_food, 60.0)
    bad_meal = meal0.model_copy(update={"items": [*meal0.items, extra]})
    bad_day = day0.model_copy(update={"meals": [bad_meal, *day0.meals[1:]]})
    tampered = _rebuild_plan_totals(
        valid_macro_plan.model_copy(update={"days": [bad_day, *valid_macro_plan.days[1:]]})
    )

    report = make_verifier().verify(tampered)
    assert report.overall_status == "FAIL"
    failed = {check.rule for check in report.checks if check.status == "FAIL"}
    assert "daily_energy" in failed


def test_detecta_desvio_de_macronutrientes_y_radm(
    valid_macro_plan: WeeklyPlan, valid_radm_plan: WeeklyPlan
) -> None:
    tight_protein_profile = valid_macro_plan.profile.model_copy(
        update={
            "targets": valid_macro_plan.profile.targets.model_copy(
                update={"protein_g": 220.0}
            )
        }
    )
    bad_macro = valid_macro_plan.model_copy(update={"profile": tight_protein_profile})
    report_macro = make_verifier().verify(bad_macro)
    assert report_macro.overall_status == "FAIL"
    assert any(
        c.rule == "daily_protein" and c.status == "FAIL" for c in report_macro.checks
    )

    fat_food = max(
        repository().list(category="grasa"),
        key=lambda food: food.nutrition_per_100g.fat_g,
    )
    day0 = valid_radm_plan.days[0]
    meal0 = day0.meals[0]
    extra_fat = _item_from_food(fat_food, 35.0)
    bad_meal = meal0.model_copy(update={"items": [*meal0.items, extra_fat]})
    bad_day = day0.model_copy(update={"meals": [bad_meal, *day0.meals[1:]]})
    tampered_radm = _rebuild_plan_totals(
        valid_radm_plan.model_copy(update={"days": [bad_day, *valid_radm_plan.days[1:]]})
    )
    report_radm = make_verifier().verify(tampered_radm)
    assert report_radm.overall_status == "FAIL"
    assert any(c.rule == "daily_fat" and c.status == "FAIL" for c in report_radm.checks)


def test_detecta_manipulacion_aritmetica_en_totales(
    valid_macro_plan: WeeklyPlan,
) -> None:
    day0 = valid_macro_plan.days[0]
    tampered_totals = day0.totals.model_copy(update={"energy_kcal": 2000.0})
    bad_day = day0.model_copy(update={"totals": tampered_totals})
    tampered = valid_macro_plan.model_copy(
        update={"days": [bad_day, *valid_macro_plan.days[1:]]}
    )

    report = make_verifier().verify(tampered)
    assert report.overall_status == "FAIL"
    failed = {check.rule for check in report.checks if check.status == "FAIL"}
    assert "arithmetic_consistency" in failed


def test_detecta_alimento_inexistente_en_catalogo(
    valid_macro_plan: WeeklyPlan,
) -> None:
    day0 = valid_macro_plan.days[0]
    meal0 = day0.meals[0]
    ghost = PlanItem(
        food_id="arepa-inventada-999",
        name="Arepa inventada",
        grams=100.0,
        nutrition=NutritionTotals(energy_kcal=200.0, protein_g=5.0, carbs_g=40.0, fat_g=2.0),
    )
    bad_meal = meal0.model_copy(update={"items": [ghost, *meal0.items[1:]]})
    bad_day = day0.model_copy(update={"meals": [bad_meal, *day0.meals[1:]]})
    tampered = _rebuild_plan_totals(
        valid_macro_plan.model_copy(update={"days": [bad_day, *valid_macro_plan.days[1:]]})
    )

    assert _rule_status(tampered, "catalog_existence") == "FAIL"


def test_detecta_alimento_excluido_por_categoria_etiqueta_y_nombre(
    valid_radm_plan: WeeklyPlan,
) -> None:
    fish = next(f for f in repository().list(limit=None) if f.category == "pescado")
    chicken = next(f for f in repository().list(limit=None) if "pollo" in f.name.lower())
    high_fat = next(
        f for f in repository().list(limit=None) if "alto-en-grasa" in f.tags
    )

    day0 = valid_radm_plan.days[0]
    meal1 = day0.meals[1]
    injected_items = [
        _item_from_food(fish, fish.portion_bounds_g.min_g),
        _item_from_food(chicken, chicken.portion_bounds_g.min_g),
        _item_from_food(high_fat, high_fat.portion_bounds_g.min_g),
    ]
    bad_meal = meal1.model_copy(update={"items": injected_items})
    bad_day = day0.model_copy(update={"meals": [day0.meals[0], bad_meal, *day0.meals[2:]]})
    constrained_profile = NutritionProfile(
        targets=valid_radm_plan.profile.targets,
        constraints=NutritionConstraints(
            excluded_categories=["pescado"],
            excluded_tags=["alto-en-grasa"],
            excluded_foods=["pollo"],
        ),
        signals=valid_radm_plan.profile.signals,
    )
    tampered = _rebuild_plan_totals(
        valid_radm_plan.model_copy(
            update={"profile": constrained_profile, "days": [bad_day, *valid_radm_plan.days[1:]]}
        )
    )

    report = make_verifier().verify(tampered)
    assert report.overall_status == "FAIL"
    exclusions = next(c for c in report.checks if c.rule == "exclusions")
    assert exclusions.status == "FAIL"
    assert len(exclusions.violations) >= 3


def test_detecta_meal_slot_incompatible_y_conteo_invalido(
    valid_radm_plan: WeeklyPlan,
) -> None:
    lunch_only = next(
        f for f in repository().list(limit=None) if "desayuno" not in f.meal_slots
    )
    day0 = valid_radm_plan.days[0]
    breakfast = day0.meals[0]
    bad_breakfast = breakfast.model_copy(
        update={"items": [_item_from_food(lunch_only, lunch_only.portion_bounds_g.min_g)]}
    )
    empty_merienda = day0.meals[3].model_copy(update={"items": []})
    bad_day = day0.model_copy(
        update={"meals": [bad_breakfast, day0.meals[1], day0.meals[2], empty_merienda]}
    )
    tampered = _rebuild_plan_totals(
        valid_radm_plan.model_copy(update={"days": [bad_day, *valid_radm_plan.days[1:]]})
    )

    report = make_verifier().verify(tampered)
    assert report.overall_status == "FAIL"
    slot_check = next(c for c in report.checks if c.rule == "meal_slots")
    assert slot_check.status == "FAIL"
    assert len(slot_check.violations) >= 2


def test_detecta_exceso_de_repeticion_semanal_y_diaria(
    valid_radm_plan: WeeklyPlan,
) -> None:
    report_strict = make_verifier(max_repetitions_per_food=1).verify(valid_radm_plan)
    assert report_strict.overall_status == "FAIL"
    assert any(
        c.rule == "weekly_variety" and c.status == "FAIL" for c in report_strict.checks
    )

    day0 = valid_radm_plan.days[0]
    dup_item = day0.meals[0].items[0]
    food = repository().get(dup_item.food_id)
    assert food is not None
    bad_dinner = day0.meals[2].model_copy(
        update={"items": [*day0.meals[2].items, _item_from_food(food, food.portion_bounds_g.min_g)]}
    )
    bad_day = day0.model_copy(
        update={"meals": [day0.meals[0], day0.meals[1], bad_dinner, day0.meals[3]]}
    )
    tampered = _rebuild_plan_totals(
        valid_radm_plan.model_copy(update={"days": [bad_day, *valid_radm_plan.days[1:]]})
    )
    assert _rule_status(tampered, "weekly_variety") == "FAIL"


def test_detecta_violacion_de_limite_de_frecuencia(
    valid_radm_plan: WeeklyPlan,
) -> None:
    first_item = valid_radm_plan.days[0].meals[0].items[0]
    food = repository().get(first_item.food_id)
    assert food is not None
    # Forzar 2 apariciones en dias distintos y poner limite max_per_week=1
    day1 = valid_radm_plan.days[1]
    meal_d1 = day1.meals[0]
    extra = _item_from_food(food, food.portion_bounds_g.min_g)
    day1_updated = day1.model_copy(
        update={"meals": [meal_d1.model_copy(update={"items": [extra]}), *day1.meals[1:]]}
    )
    limited_profile = NutritionProfile(
        targets=valid_radm_plan.profile.targets,
        constraints=NutritionConstraints(
            frequency_limits=[
                FrequencyLimit(target=food.category, kind="category", max_per_week=1)
            ]
        ),
        signals=valid_radm_plan.profile.signals,
    )
    tampered = _rebuild_plan_totals(
        valid_radm_plan.model_copy(
            update={
                "profile": limited_profile,
                "days": [valid_radm_plan.days[0], day1_updated, *valid_radm_plan.days[2:]],
            }
        )
    )

    assert _rule_status(tampered, "frequency_limits") == "FAIL"


def test_reporta_estado_infeasible_time_limit_y_estructura_corrupta(
    valid_macro_plan: WeeklyPlan,
) -> None:
    zero = NutritionTotals(energy_kcal=0, protein_g=0, carbs_g=0, fat_g=0)
    infeasible_plan = WeeklyPlan(
        id="plan_111111111111",
        created_at=valid_macro_plan.created_at,
        profile=valid_macro_plan.profile,
        days=[],
        weekly_totals=zero,
        daily_average=zero,
        solver=SolverMetadata(
            status="infeasible",
            solver_name="appsi_highs",
            termination_condition="infeasible",
            solve_time_sec=0.1,
            time_limit_sec=10,
            has_solution=False,
        ),
    )
    infeasible_report = make_verifier().verify(infeasible_plan)
    assert infeasible_report.overall_status == "FAIL"
    assert infeasible_report.outcome == "infeasible_proven"
    assert next(c for c in infeasible_report.checks if c.rule == "plan_structure").status == "PASS"

    timeout_plan = infeasible_plan.model_copy(
        update={
            "solver": infeasible_plan.solver.model_copy(
                update={"status": "time_limit", "termination_condition": "maxtimelimit"}
            )
        }
    )
    timeout_report = make_verifier().verify(timeout_plan)
    assert timeout_report.overall_status == "FAIL"
    assert timeout_report.outcome == "time_limit_no_solution"

    corrupt_plan = WeeklyPlan.model_construct(
        id="plan_222222222222",
        request_id=None,
        created_at=valid_macro_plan.created_at,
        profile=valid_macro_plan.profile,
        days=valid_macro_plan.days[:6],
        weekly_totals=valid_macro_plan.weekly_totals,
        daily_average=valid_macro_plan.daily_average,
        solver=valid_macro_plan.solver,
        warnings=[],
        verification=None,
    )
    corrupt_report = make_verifier().verify(corrupt_plan)
    assert corrupt_report.overall_status == "FAIL"
    assert corrupt_report.outcome == "verified_fail"
    assert next(c for c in corrupt_report.checks if c.rule == "plan_structure").status == "FAIL"

    inconsistent_empty = WeeklyPlan.model_construct(
        id="plan_333333333333",
        request_id=None,
        created_at=valid_macro_plan.created_at,
        profile=valid_macro_plan.profile,
        days=[],
        weekly_totals=zero,
        daily_average=zero,
        solver=SolverMetadata(
            status="optimal",
            solver_name="appsi_highs",
            termination_condition="optimal",
            solve_time_sec=0.1,
            time_limit_sec=10,
            has_solution=False,
        ),
        warnings=[],
        verification=None,
    )
    inconsistent_report = make_verifier().verify(inconsistent_empty)
    assert inconsistent_report.overall_status == "FAIL"
    assert inconsistent_report.outcome == "inconsistent_no_solution"


def _request_document(
    request_id: str,
    profile: NutritionProfile,
    *,
    status: RequestStatus = "confirmed",
) -> DietRequestDocument:
    confirmed = status == "confirmed"
    return DietRequestDocument(
        id=request_id,
        created_at=datetime.now(UTC),
        raw_text="Plan semanal de referencia para la prueba de procedencia",
        interpreted_profile=profile,
        validation_report=ProfileValidationReport(
            ready_for_optimization=True, grounding=GroundingReport()
        ),
        confirmed_profile=profile if confirmed else None,
        reviewed_by="nutricionista" if confirmed else None,
        confirmed_at=datetime.now(UTC) if confirmed else None,
        status=status,
        llm_audit=LLMAudit(
            provider="gemini",
            requested_model="gemini-2.5-flash",
            prompt_version="1.0.0",
            structured_output_mode="json_schema",
            latency_ms=10,
            models_snapshot_hash="0" * 40,
            raw_response="{}",
        ),
    )


def test_procedencia_contrasta_el_perfil_confirmado(
    valid_radm_plan: WeeklyPlan, tmp_path: Path
) -> None:
    request_id = "req_000000000001"
    requests = JsonRequestRepository(tmp_path)
    requests.save(_request_document(request_id, valid_radm_plan.profile))
    plan = valid_radm_plan.model_copy(update={"request_id": request_id})
    verifier = PlanVerifier(repository(), requests=requests)

    report = verifier.verify(plan)
    provenance = next(c for c in report.checks if c.rule == "profile_provenance")
    assert provenance.status == "PASS"

    other_profile = LLMProfileDraft(target_kcal=2200).to_profile()
    tampered = plan.model_copy(update={"profile": other_profile})
    provenance = next(
        c for c in verifier.verify(tampered).checks if c.rule == "profile_provenance"
    )
    assert provenance.status == "FAIL"
    assert any("no coincide" in item for item in provenance.violations)

    requests.save(_request_document(request_id, valid_radm_plan.profile, status="interpreted"))
    provenance = next(c for c in verifier.verify(plan).checks if c.rule == "profile_provenance")
    assert provenance.status == "FAIL"
    assert any("confirmed" in item for item in provenance.violations)

    missing = plan.model_copy(update={"request_id": "req_000000000099"})
    provenance = next(
        c for c in verifier.verify(missing).checks if c.rule == "profile_provenance"
    )
    assert provenance.status == "FAIL"

    without_request = verifier.verify(valid_radm_plan)
    provenance = next(
        c for c in without_request.checks if c.rule == "profile_provenance"
    )
    assert provenance.status == "SKIPPED"


def test_preferencias_son_blandas_y_dejan_traza(
    valid_radm_plan: WeeklyPlan,
) -> None:
    present_item = valid_radm_plan.days[0].meals[0].items[0]
    present_profile = NutritionProfile(
        targets=valid_radm_plan.profile.targets,
        constraints=NutritionConstraints(
            preferred_items=[PreferredRule(item=present_item.name)]
        ),
        signals=valid_radm_plan.profile.signals,
    )
    report = make_verifier().verify(
        valid_radm_plan.model_copy(update={"profile": present_profile})
    )
    preferences = next(c for c in report.checks if c.rule == "preferences")
    assert preferences.status == "PASS"
    assert "1/1" in preferences.message

    missing_profile = NutritionProfile(
        targets=valid_radm_plan.profile.targets,
        constraints=NutritionConstraints(
            preferred_items=[PreferredRule(item="caviar-beluga-inexistente")]
        ),
        signals=valid_radm_plan.profile.signals,
    )
    report = make_verifier().verify(
        valid_radm_plan.model_copy(update={"profile": missing_profile})
    )
    preferences = next(c for c in report.checks if c.rule == "preferences")
    assert preferences.status == "PASS"
    assert any("caviar-beluga-inexistente" in warning for warning in report.warnings)


def test_detecta_frecuencia_por_alimento_y_por_etiqueta(
    valid_radm_plan: WeeklyPlan,
) -> None:
    first_item = valid_radm_plan.days[0].meals[0].items[0]
    food = repository().get(first_item.food_id)
    assert food is not None
    tag = next(iter(food.tags))

    day1 = valid_radm_plan.days[1]
    extra = _item_from_food(food, food.portion_bounds_g.min_g)
    day1_updated = day1.model_copy(
        update={
            "meals": [
                day1.meals[0].model_copy(update={"items": [extra]}),
                *day1.meals[1:],
            ]
        }
    )
    days = [
        valid_radm_plan.days[0],
        day1_updated,
        *valid_radm_plan.days[2:],
    ]

    for limit in (
        FrequencyLimit(target=food.name, kind="food", max_per_week=1),
        FrequencyLimit(target=tag, kind="tag", max_per_week=1),
    ):
        profile = NutritionProfile(
            targets=valid_radm_plan.profile.targets,
            constraints=NutritionConstraints(frequency_limits=[limit]),
            signals=valid_radm_plan.profile.signals,
        )
        tampered = _rebuild_plan_totals(
            valid_radm_plan.model_copy(update={"profile": profile, "days": days})
        )
        report = make_verifier().verify(tampered)
        frequency = next(c for c in report.checks if c.rule == "frequency_limits")
        assert frequency.status == "FAIL"

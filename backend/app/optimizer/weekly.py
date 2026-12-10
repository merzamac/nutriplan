"""Optimizador MILP del plan semanal (Pyomo + HiGHS).

Formulacion: para cada alimento elegible, dia y momento del dia se decide una
cantidad continua de gramos (`x`) y una variable binaria de presencia (`y`).
El aporte nutricional del catalogo ya esta normalizado por 100 g de porcion
comestible en el estado de preparacion declarado.

Restricciones:
- energia diaria y macronutrientes con tolerancias;
- porciones minimas/maximas por alimento;
- compatibilidad con el momento del dia;
- exclusiones por alimento, categoria o etiqueta;
- reglas de variedad y limites de frecuencia;
- al menos una preparacion por comida.

El objetivo minimiza el gramaje total, con una penalizacion suave sobre los
alimentos procesados/enlatados y sobre la categoria `preparacion`, para evitar
que el optimizador concentre el plan en productos industrializados o platos
preparados solo porque son mas densos energeticamente. La penalizacion es
configurable y no altera la factibilidad: unicamente desempata entre soluciones.

Estados del solver: `optimal`, `infeasible` (demostrada), `time_limit` y `error`.
"""

from __future__ import annotations

import secrets
import time
from dataclasses import dataclass
from datetime import UTC, datetime

import pyomo.environ as pyo
from pyomo.contrib.appsi.solvers import Highs

from app.core.radm import RADM
from app.repositories.food_repository import FoodRepository, matches_term, normalize
from app.schemas.food import FoodItem, MealSlot, NutritionPer100g
from app.schemas.plan import (
    DAY_LABELS,
    SLOTS,
    DayPlan,
    MealPlan,
    NutritionTotals,
    PlanItem,
    PlanStatus,
    SolverMetadata,
    WeeklyPlan,
)
from app.schemas.profile import NutritionProfile

DAYS = range(7)
MACRO_SPECS: tuple[tuple[str, float, str], ...] = (
    ("protein_g", 4.0, "protein"),
    ("fat_g", 9.0, "fat"),
    ("carbs_g", 4.0, "carbs"),
)
PROCESSED_STATES: frozenset[str] = frozenset({"procesado", "enlatado"})
PROCESSED_CATEGORIES: frozenset[str] = frozenset({"preparacion"})


class OptimizationError(Exception):
    """Error de entrada o de configuracion del optimizador."""


class _NoEligibleSlot(Exception):
    """Ningun alimento elegible puede cubrir un momento del dia."""


@dataclass(frozen=True)
class _Outcome:
    status: PlanStatus
    termination_condition: str
    objective_value: float | None
    solve_time_sec: float
    has_solution: bool
    message: str | None


class WeeklyPlanOptimizer:
    """Construye y resuelve el modelo semanal para un perfil confirmado."""

    def __init__(
        self,
        foods: FoodRepository,
        *,
        time_limit_sec: int = 60,
        mip_gap: float = 0.05,
        solver_name: str = "appsi_highs",
        max_repetitions_per_food: int = 4,
        min_items_per_meal: int = 2,
        max_items_per_meal: int = 4,
        processed_penalty: float = 1.0,
    ) -> None:
        if min_items_per_meal > max_items_per_meal:
            raise OptimizationError(
                "min_items_per_meal no puede superar max_items_per_meal"
            )
        if solver_name != "appsi_highs":
            raise OptimizationError(f"solver no soportado: {solver_name}")
        if processed_penalty < 0:
            raise OptimizationError("processed_penalty no puede ser negativo")
        self._foods = foods
        self._time_limit = time_limit_sec
        self._mip_gap = mip_gap
        self._solver_name = solver_name
        self._max_repetitions = max_repetitions_per_food
        self._min_items = min_items_per_meal
        self._max_items = max_items_per_meal
        self._processed_penalty = processed_penalty

    def generate(
        self, profile: NutritionProfile, *, request_id: str | None = None
    ) -> WeeklyPlan:
        if profile.targets.target_kcal is None:
            raise OptimizationError(
                "el perfil no tiene target_kcal; no se puede optimizar"
            )

        foods = list(self._foods.list(limit=None))
        eligible = self._eligible_foods(profile, foods)
        warnings: list[str] = []
        if not eligible:
            return self._empty_plan(
                profile,
                request_id,
                status="infeasible",
                termination=None,
                solve_time=0.0,
                message="no quedan alimentos elegibles tras aplicar las exclusiones",
                warnings=warnings,
            )

        preferred = self._preferred_index(profile, eligible, warnings)
        frequency = self._frequency_constraints(profile, eligible, warnings)

        try:
            model, index, by_id = self._build_model(
                profile, eligible, preferred, frequency
            )
        except _NoEligibleSlot as error:
            return self._empty_plan(
                profile,
                request_id,
                status="infeasible",
                termination=None,
                solve_time=0.0,
                message=str(error),
                warnings=warnings,
            )

        outcome = self._solve(model)
        if not outcome.has_solution:
            return self._empty_plan(
                profile,
                request_id,
                status=outcome.status,
                termination=outcome.termination_condition,
                solve_time=outcome.solve_time_sec,
                message=outcome.message,
                warnings=warnings,
            )

        days = self._build_days(model, index, by_id)
        weekly = _sum_totals([day.totals for day in days])
        average = NutritionTotals(
            energy_kcal=round(weekly.energy_kcal / 7, 2),
            protein_g=round(weekly.protein_g / 7, 2),
            carbs_g=round(weekly.carbs_g / 7, 2),
            fat_g=round(weekly.fat_g / 7, 2),
        )
        if outcome.status == "time_limit":
            warnings.append(
                "tiempo limite alcanzado: se devuelve la mejor solucion factible "
                "encontrada, sin prueba de optimalidad"
            )

        return WeeklyPlan(
            id=_new_plan_id(),
            request_id=request_id,
            created_at=datetime.now(UTC),
            profile=profile,
            days=days,
            weekly_totals=weekly,
            daily_average=average,
            solver=SolverMetadata(
                status=outcome.status,
                solver_name=self._solver_name,
                termination_condition=outcome.termination_condition,
                objective_value=outcome.objective_value,
                solve_time_sec=outcome.solve_time_sec,
                time_limit_sec=self._time_limit,
                has_solution=True,
                message=outcome.message,
            ),
            warnings=warnings,
        )

    # ------------------------------------------------------------------ datos

    def _eligible_foods(
        self, profile: NutritionProfile, foods: list[FoodItem]
    ) -> list[FoodItem]:
        constraints = profile.constraints
        excluded_categories = set(constraints.excluded_categories)
        excluded_tags = {normalize(tag) for tag in constraints.excluded_tags}
        excluded_ids: set[str] = set()
        for term in constraints.excluded_foods:
            excluded_ids.update(
                food.id for food in foods if matches_term(term, food.name)
            )

        eligible: list[FoodItem] = []
        for food in foods:
            if food.category in excluded_categories:
                continue
            if {normalize(tag) for tag in food.tags} & excluded_tags:
                continue
            if food.id in excluded_ids:
                continue
            eligible.append(food)
        return eligible

    def _preferred_index(
        self,
        profile: NutritionProfile,
        eligible: list[FoodItem],
        warnings: list[str],
    ) -> set[tuple[str, int, MealSlot]]:
        preferred: set[tuple[str, int, MealSlot]] = set()
        for rule in profile.constraints.preferred_items:
            matched = [food for food in eligible if matches_term(rule.item, food.name)]
            if not matched:
                warnings.append(
                    f"preferencia '{rule.item}' no coincide con el catalogo"
                )
                continue
            for food in matched:
                slots: tuple[MealSlot, ...]
                if rule.meal_slot is None:
                    slots = tuple(food.meal_slots)
                elif rule.meal_slot in food.meal_slots:
                    slots = (rule.meal_slot,)
                else:
                    warnings.append(
                        f"'{food.name}' no es compatible con {rule.meal_slot}"
                    )
                    continue
                for day in DAYS:
                    for slot in slots:
                        preferred.add((food.id, day, slot))
        return preferred

    def _frequency_constraints(
        self,
        profile: NutritionProfile,
        eligible: list[FoodItem],
        warnings: list[str],
    ) -> list[tuple[set[str], int, str]]:
        constraints: list[tuple[set[str], int, str]] = []
        for limit in profile.constraints.frequency_limits:
            if limit.kind == "food":
                ids = {
                    food.id for food in eligible if matches_term(limit.target, food.name)
                }
            elif limit.kind == "tag":
                tag = normalize(limit.target)
                ids = {
                    food.id
                    for food in eligible
                    if tag in {normalize(item) for item in food.tags}
                }
            else:
                category = normalize(limit.target)
                ids = {
                    food.id
                    for food in eligible
                    if normalize(food.category) == category
                }
            if not ids:
                warnings.append(
                    f"limite de frecuencia '{limit.target}' no coincide con el catalogo"
                )
                continue
            constraints.append(
                (
                    ids,
                    limit.max_per_week,
                    f"max {limit.max_per_week}/semana para {limit.target}",
                )
            )
        return constraints

    # ----------------------------------------------------------------- modelo

    def _build_model(
        self,
        profile: NutritionProfile,
        eligible: list[FoodItem],
        preferred: set[tuple[str, int, MealSlot]],
        frequency: list[tuple[set[str], int, str]],
    ) -> tuple[pyo.ConcreteModel, list[tuple[str, int, MealSlot]], dict[str, FoodItem]]:
        by_id = {food.id: food for food in eligible}
        index: list[tuple[str, int, MealSlot]] = [
            (food.id, day, slot)
            for food in eligible
            for day in DAYS
            for slot in food.meal_slots
        ]

        slot_foods: dict[tuple[int, MealSlot], list[str]] = {
            (day, slot): [] for day in DAYS for slot in SLOTS
        }
        day_foods: dict[int, list[tuple[str, MealSlot]]] = {day: [] for day in DAYS}
        for food_id, day, slot in index:
            slot_foods[(day, slot)].append(food_id)
            day_foods[day].append((food_id, slot))

        for (day, slot), members in slot_foods.items():
            if not members:
                raise _NoEligibleSlot(
                    f"no hay alimentos elegibles para {slot} el dia {day + 1}"
                )

        model = pyo.ConcreteModel("plan_semanal")
        model.FDS = pyo.Set(initialize=index, dimen=3)
        model.x = pyo.Var(model.FDS, within=pyo.NonNegativeReals)
        model.y = pyo.Var(model.FDS, within=pyo.Binary)

        model.links = pyo.ConstraintList()
        for food_id, day, slot in index:
            bounds = by_id[food_id].portion_bounds_g
            model.links.add(
                model.x[food_id, day, slot]
                >= bounds.min_g * model.y[food_id, day, slot]
            )
            model.links.add(
                model.x[food_id, day, slot]
                <= bounds.max_g * model.y[food_id, day, slot]
            )

        model.meals = pyo.ConstraintList()
        for day in DAYS:
            for slot in SLOTS:
                members = slot_foods[(day, slot)]
                presence = pyo.quicksum(
                    model.y[food_id, day, slot] for food_id in members
                )
                if self._min_items > 0:
                    model.meals.add(presence >= self._min_items)
                model.meals.add(presence <= self._max_items)

        targets = profile.targets
        kcal = targets.target_kcal
        assert kcal is not None  # validado en generate
        model.nutrition = pyo.ConstraintList()
        for day in DAYS:
            energy = pyo.quicksum(
                model.x[food_id, day, slot]
                * by_id[food_id].nutrition_per_100g.energy_kcal
                / 100.0
                for food_id, slot in day_foods[day]
            )
            model.nutrition.add(energy >= kcal * (1 - targets.kcal_tolerance_pct))
            model.nutrition.add(energy <= kcal * (1 + targets.kcal_tolerance_pct))

            macro_targets = {
                "protein_g": targets.protein_g,
                "fat_g": targets.fat_g,
                "carbs_g": targets.carbs_g,
            }
            for attribute, factor, nutrient in MACRO_SPECS:
                total = pyo.quicksum(
                    model.x[food_id, day, slot]
                    * _macro_grams(by_id[food_id].nutrition_per_100g, attribute)
                    / 100.0
                    for food_id, slot in day_foods[day]
                )
                target_g = macro_targets[attribute]
                if target_g is None:
                    low_pct, high_pct = RADM[nutrient]
                    low = low_pct * kcal / (factor * 100.0)
                    high = high_pct * kcal / (factor * 100.0)
                else:
                    tolerance = targets.macro_tolerance_pct
                    low = target_g * (1 - tolerance)
                    high = target_g * (1 + tolerance)
                model.nutrition.add(total >= low)
                model.nutrition.add(total <= high)

        model.variety = pyo.ConstraintList()
        for food in eligible:
            occurrences = [
                model.y[food.id, day, slot]
                for day in DAYS
                for slot in food.meal_slots
            ]
            model.variety.add(pyo.quicksum(occurrences) <= self._max_repetitions)

        model.daily_once = pyo.ConstraintList()
        for food in eligible:
            for day in DAYS:
                occurrences = [
                    model.y[food.id, day, slot] for slot in food.meal_slots
                ]
                model.daily_once.add(pyo.quicksum(occurrences) <= 1)

        model.frequency = pyo.ConstraintList()
        for ids, max_per_week, _description in frequency:
            frequency_members = [item for item in index if item[0] in ids]
            if frequency_members:
                model.frequency.add(
                    pyo.quicksum(model.y[item] for item in frequency_members)
                    <= max_per_week
                )

        processed = [
            item
            for item in index
            if by_id[item[0]].preparation_state in PROCESSED_STATES
            or by_id[item[0]].category in PROCESSED_CATEGORIES
        ]
        model.objective = pyo.Objective(
            expr=pyo.quicksum(model.x[item] for item in index)
            + 0.05 * pyo.quicksum(model.y[item] for item in index)
            - 0.05 * pyo.quicksum(model.y[item] for item in preferred)
            + self._processed_penalty
            * pyo.quicksum(model.x[item] for item in processed),
            sense=pyo.minimize,
        )
        return model, index, by_id

    # ----------------------------------------------------------------- solver

    def _solve(self, model: pyo.ConcreteModel) -> _Outcome:
        solver = Highs()
        solver.config.time_limit = self._time_limit
        solver.config.mip_gap = self._mip_gap
        solver.config.load_solution = False

        started = time.perf_counter()
        try:
            results = solver.solve(model)
        except Exception as error:  # noqa: BLE001 - se reporta como estado error
            return _Outcome(
                status="error",
                termination_condition="exception",
                objective_value=None,
                solve_time_sec=round(time.perf_counter() - started, 3),
                has_solution=False,
                message=f"error al resolver: {error}",
            )
        elapsed = round(time.perf_counter() - started, 3)

        raw = results.termination_condition
        condition = str(getattr(raw, "name", raw)).lower()
        objective = getattr(results, "best_feasible_objective", None)
        objective_value = float(objective) if objective is not None else None
        has_solution = objective_value is not None
        if has_solution:
            results.solution_loader.load_vars()

        if condition == "optimal":
            return _Outcome("optimal", condition, objective_value, elapsed, True, None)
        if condition in {"infeasible", "infeasibleorunbounded"}:
            return _Outcome(
                "infeasible",
                condition,
                None,
                elapsed,
                False,
                "el solver demostro que el perfil es infactible",
            )
        if condition in {"maxtimelimit", "timelimit", "maxiterations"}:
            message = (
                "se encontro una solucion factible, pero no se probo su optimalidad"
                if has_solution
                else "tiempo limite alcanzado sin solucion factible"
            )
            return _Outcome(
                "time_limit", condition, objective_value, elapsed, has_solution, message
            )
        return _Outcome(
            "error",
            condition,
            objective_value,
            elapsed,
            has_solution,
            f"terminacion no reconocida: {condition}",
        )

    # --------------------------------------------------------------- ensamble

    def _build_days(
        self,
        model: pyo.ConcreteModel,
        index: list[tuple[str, int, MealSlot]],
        by_id: dict[str, FoodItem],
    ) -> list[DayPlan]:
        per_meal: dict[tuple[int, MealSlot], list[PlanItem]] = {}
        for food_id, day, slot in index:
            quantity = model.x[food_id, day, slot].value
            chosen = model.y[food_id, day, slot].value
            if quantity is None or chosen is None or chosen < 0.5:
                continue
            grams = round(float(quantity), 1)
            if grams <= 0:
                continue
            food = by_id[food_id]
            nutrition = food.nutrition_per_100g
            item = PlanItem(
                food_id=food.id,
                name=food.name,
                grams=grams,
                nutrition=NutritionTotals(
                    energy_kcal=round(nutrition.energy_kcal * grams / 100.0, 2),
                    protein_g=round(nutrition.protein_g * grams / 100.0, 2),
                    carbs_g=round(nutrition.carbs_g * grams / 100.0, 2),
                    fat_g=round(nutrition.fat_g * grams / 100.0, 2),
                ),
            )
            per_meal.setdefault((day, slot), []).append(item)

        days: list[DayPlan] = []
        for day in DAYS:
            meals: list[MealPlan] = []
            for slot in SLOTS:
                items = sorted(
                    per_meal.get((day, slot), []), key=lambda item: item.name
                )
                meals.append(
                    MealPlan(
                        slot=slot,
                        items=items,
                        totals=_sum_items(items),
                    )
                )
            days.append(
                DayPlan(
                    day_index=day,
                    label=DAY_LABELS[day],
                    meals=meals,
                    totals=_sum_totals([meal.totals for meal in meals]),
                )
            )
        return days

    def _empty_plan(
        self,
        profile: NutritionProfile,
        request_id: str | None,
        *,
        status: PlanStatus,
        termination: str | None,
        solve_time: float,
        message: str | None,
        warnings: list[str],
    ) -> WeeklyPlan:
        return WeeklyPlan(
            id=_new_plan_id(),
            request_id=request_id,
            created_at=datetime.now(UTC),
            profile=profile,
            days=[],
            weekly_totals=_zero_totals(),
            daily_average=_zero_totals(),
            solver=SolverMetadata(
                status=status,
                solver_name=self._solver_name,
                termination_condition=termination,
                objective_value=None,
                solve_time_sec=solve_time,
                time_limit_sec=self._time_limit,
                has_solution=False,
                message=message,
            ),
            warnings=warnings,
        )


def _new_plan_id() -> str:
    return f"plan_{secrets.token_hex(6)}"


def _macro_grams(nutrition: NutritionPer100g, attribute: str) -> float:
    if attribute == "protein_g":
        return nutrition.protein_g
    if attribute == "fat_g":
        return nutrition.fat_g
    return nutrition.carbs_g


def _zero_totals() -> NutritionTotals:
    return NutritionTotals(energy_kcal=0.0, protein_g=0.0, carbs_g=0.0, fat_g=0.0)


def _sum_totals(totals: list[NutritionTotals]) -> NutritionTotals:
    return NutritionTotals(
        energy_kcal=round(sum(item.energy_kcal for item in totals), 2),
        protein_g=round(sum(item.protein_g for item in totals), 2),
        carbs_g=round(sum(item.carbs_g for item in totals), 2),
        fat_g=round(sum(item.fat_g for item in totals), 2),
    )


def _sum_items(items: list[PlanItem]) -> NutritionTotals:
    return _sum_totals([item.nutrition for item in items])

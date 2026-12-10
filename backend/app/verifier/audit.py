"""Verificador independiente de planes semanales en Python puro (Fase 4).

Este modulo audita un `WeeklyPlan` frente al `NutritionProfile` confirmado y al
catalogo real (`FoodRepository`), recalculando energia, macronutrientes,
exclusiones, porciones y reglas de variedad de manera totalmente independiente
del optimizador MILP (`pyomo`/`highspy`) y del interprete LLM.
"""

from __future__ import annotations

import secrets
from collections import Counter
from datetime import UTC, datetime

from app.core.radm import RADM
from app.repositories.food_repository import FoodRepository, matches_term, normalize
from app.repositories.request_repository import RequestRepository
from app.schemas.food import FoodItem, MealSlot
from app.schemas.nutrition import NutritionTotals
from app.schemas.plan import SLOTS, WeeklyPlan
from app.schemas.verification import (
    DayNutritionAudit,
    RuleCheckResult,
    VerificationOutcome,
    VerificationReport,
    VerificationStatus,
)

# Margenes explicitos para absorber el redondeo a 0.1 g del optimizador.
# Exclusiones, meal_slots, variedad y limites de frecuencia mantienen tolerancia cero.
DEFAULT_KCAL_ROUNDING_MARGIN = 2.0
DEFAULT_MACRO_ROUNDING_MARGIN_G = 0.5
DEFAULT_ARITHMETIC_ITEM_TOL = 0.25
DEFAULT_ARITHMETIC_DAY_TOL = 1.0
DEFAULT_ARITHMETIC_WEEK_TOL = 3.0

EXPECTED_DAYS = 7
PORTION_FLOAT_EPSILON = 1e-6

MACRO_SPECS: tuple[tuple[str, str, float, str], ...] = (
    ("daily_protein", "protein_g", 4.0, "protein"),
    ("daily_fat", "fat_g", 9.0, "fat"),
    ("daily_carbs", "carbs_g", 4.0, "carbs"),
)

NUTRIENT_FIELDS: tuple[str, ...] = ("energy_kcal", "protein_g", "carbs_g", "fat_g")


class PlanVerifier:
    """Audita de forma independiente la validez nutricional y operativa de un plan."""

    def __init__(
        self,
        foods: FoodRepository,
        *,
        requests: RequestRepository | None = None,
        max_repetitions_per_food: int = 4,
        min_items_per_meal: int = 2,
        max_items_per_meal: int = 4,
        kcal_rounding_margin: float = DEFAULT_KCAL_ROUNDING_MARGIN,
        macro_rounding_margin_g: float = DEFAULT_MACRO_ROUNDING_MARGIN_G,
        arithmetic_item_tol: float = DEFAULT_ARITHMETIC_ITEM_TOL,
        arithmetic_day_tol: float = DEFAULT_ARITHMETIC_DAY_TOL,
        arithmetic_week_tol: float = DEFAULT_ARITHMETIC_WEEK_TOL,
    ) -> None:
        self._foods = foods
        self._requests = requests
        self._max_repetitions = max_repetitions_per_food
        self._min_items = min_items_per_meal
        self._max_items = max_items_per_meal
        self._kcal_margin = kcal_rounding_margin
        self._macro_margin = macro_rounding_margin_g
        self._item_tol = arithmetic_item_tol
        self._day_tol = arithmetic_day_tol
        self._week_tol = arithmetic_week_tol

    def verify(self, plan: WeeklyPlan) -> VerificationReport:
        if not plan.solver.has_solution:
            return self._verify_no_solution(plan)
        return self._verify_with_solution(plan)

    # ----------------------------------------------------------- sin solucion

    def _verify_no_solution(self, plan: WeeklyPlan) -> VerificationReport:
        solver = plan.solver
        warnings: list[str] = []
        structure_violations: list[str] = []

        if plan.days:
            structure_violations.append("has_solution=False pero el plan contiene dias")
        if solver.status == "optimal":
            structure_violations.append(
                "solver.status='optimal' es inconsistente con has_solution=False"
            )

        if structure_violations:
            outcome: VerificationOutcome = "inconsistent_no_solution"
            structure_rule = RuleCheckResult(
                rule="plan_structure",
                status="FAIL",
                message="metadatos inconsistentes en plan sin solucion",
                violations=structure_violations,
            )
            solution_message = "estado del solver incoherente con la ausencia de solucion"
        elif solver.status == "infeasible":
            outcome = "infeasible_proven"
            structure_rule = RuleCheckResult(
                rule="plan_structure",
                status="PASS",
                message=(
                    "infactibilidad demostrada con metadatos coherentes "
                    f"(termination={solver.termination_condition or 'pre_modelo'})"
                ),
            )
            solution_message = (
                "no existe plan semanal factible: el solver demostro infactibilidad"
            )
        elif solver.status == "time_limit":
            outcome = "time_limit_no_solution"
            structure_rule = RuleCheckResult(
                rule="plan_structure",
                status="PASS",
                message="tiempo limite alcanzado sin solucion factible (metadatos coherentes)",
            )
            solution_message = (
                "no existe plan semanal factible: se alcanzo el tiempo limite sin solucion"
            )
        else:
            outcome = "solver_error"
            structure_rule = RuleCheckResult(
                rule="plan_structure",
                status="FAIL",
                message=f"el solver termino en estado de error ({solver.status})",
                violations=[solver.message or f"status={solver.status}"],
            )
            solution_message = "no se pudo generar un plan por error del solver"

        solution_rule = RuleCheckResult(
            rule="solution_available",
            status="FAIL",
            message=solution_message,
            violations=[solution_message],
        )

        skipped_names = (
            "catalog_existence",
            "arithmetic_consistency",
            "daily_energy",
            "daily_protein",
            "daily_fat",
            "daily_carbs",
            "exclusions",
            "portion_bounds",
            "meal_slots",
            "weekly_variety",
            "frequency_limits",
            "preferences",
        )
        checks: list[RuleCheckResult] = [
            structure_rule,
            solution_rule,
            self._check_provenance(plan),
        ]
        for rule_name in skipped_names:
            checks.append(
                RuleCheckResult(
                    rule=rule_name,
                    status="SKIPPED",
                    message="omitida porque el plan no contiene solucion",
                )
            )

        return self._assemble_report(
            plan=plan,
            outcome=outcome,
            checks=checks,
            daily_audit=[],
            weekly_recalc=_zero_totals(),
            average_recalc=_zero_totals(),
            warnings=warnings,
        )

    # ----------------------------------------------------------- con solucion

    def _verify_with_solution(self, plan: WeeklyPlan) -> VerificationReport:
        catalog = list(self._foods.list(limit=None))
        by_id = {food.id: food for food in catalog}
        warnings: list[str] = []

        if plan.solver.status == "time_limit":
            warnings.append(
                "el plan proviene de una terminacion por time_limit (solucion factible no optima)"
            )

        structure_rule = self._check_structure(plan)
        provenance_rule = self._check_provenance(plan)
        catalog_rule, arithmetic_rule, day_recalc_map = self._recalculate_and_check_arithmetic(
            plan, by_id
        )

        energy_rule, macro_rules, daily_audit = self._check_nutrition(
            plan, day_recalc_map
        )
        exclusions_rule = self._check_exclusions(plan, by_id)
        portions_rule = self._check_portions(plan, by_id)
        slots_rule = self._check_meal_slots(plan, by_id)
        variety_rule = self._check_weekly_variety(plan)
        frequency_rule = self._check_frequency_limits(plan, catalog)
        preferences_rule = self._check_preferences(plan, catalog, warnings)

        checks: list[RuleCheckResult] = [
            structure_rule,
            provenance_rule,
            catalog_rule,
            arithmetic_rule,
            energy_rule,
            *macro_rules,
            exclusions_rule,
            portions_rule,
            slots_rule,
            variety_rule,
            frequency_rule,
            preferences_rule,
        ]

        weekly_recalc = _sum_totals(
            [day_recalc_map[day.day_index] for day in plan.days if day.day_index in day_recalc_map]
        )
        average_recalc = (
            NutritionTotals(
                energy_kcal=round(weekly_recalc.energy_kcal / len(plan.days), 2),
                protein_g=round(weekly_recalc.protein_g / len(plan.days), 2),
                carbs_g=round(weekly_recalc.carbs_g / len(plan.days), 2),
                fat_g=round(weekly_recalc.fat_g / len(plan.days), 2),
            )
            if plan.days
            else _zero_totals()
        )

        failed = sum(1 for item in checks if item.status == "FAIL")
        outcome: VerificationOutcome = "verified_pass" if failed == 0 else "verified_fail"

        return self._assemble_report(
            plan=plan,
            outcome=outcome,
            checks=checks,
            daily_audit=daily_audit,
            weekly_recalc=weekly_recalc,
            average_recalc=average_recalc,
            warnings=warnings,
        )

    # ------------------------------------------------------------ reglas individuales

    def _check_provenance(self, plan: WeeklyPlan) -> RuleCheckResult:
        if plan.request_id is None:
            return RuleCheckResult(
                rule="profile_provenance",
                status="SKIPPED",
                message=(
                    "plan generado directamente desde un perfil; no hay solicitud "
                    "confirmada que contrastar"
                ),
            )
        if self._requests is None:
            return RuleCheckResult(
                rule="profile_provenance",
                status="SKIPPED",
                message=(
                    "verificador sin repositorio de solicitudes; no se pudo contrastar "
                    "la procedencia del perfil"
                ),
            )

        document = self._requests.get(plan.request_id)
        if document is None:
            return _result(
                "profile_provenance",
                [f"solicitud inexistente: {plan.request_id}"],
                ok_msg="la solicitud asociada al plan existe y esta confirmada",
                fail_msg="no se encontro la solicitud asociada al plan",
            )

        violations: list[str] = []
        if document.status != "confirmed":
            violations.append(
                f"la solicitud {plan.request_id} esta en estado "
                f"'{document.status}', no 'confirmed'"
            )
        if document.confirmed_profile is None:
            violations.append(
                f"la solicitud {plan.request_id} no tiene perfil confirmado"
            )
        elif plan.profile != document.confirmed_profile:
            violations.append(
                "el perfil del plan no coincide con el perfil confirmado de "
                f"{plan.request_id}"
            )

        return _result(
            "profile_provenance",
            violations,
            ok_msg="el perfil del plan coincide con el perfil confirmado de la solicitud",
            fail_msg="el plan no puede acreditar un perfil confirmado vigente",
        )

    def _check_structure(self, plan: WeeklyPlan) -> RuleCheckResult:
        violations: list[str] = []
        if plan.solver.status not in {"optimal", "time_limit"}:
            violations.append(
                f"solver.status='{plan.solver.status}' es incompatible con has_solution=True"
            )
        if len(plan.days) != EXPECTED_DAYS:
            violations.append(f"se esperaban {EXPECTED_DAYS} dias, recibidos {len(plan.days)}")
        day_indices = [day.day_index for day in plan.days]
        if set(day_indices) != set(range(EXPECTED_DAYS)) or len(day_indices) != len(
            set(day_indices)
        ):
            violations.append(f"indices de dia invalidos o duplicados: {day_indices}")

        expected_slots = set(SLOTS)
        for day in plan.days:
            slots = [meal.slot for meal in day.meals]
            if len(slots) != len(set(slots)) or set(slots) != expected_slots:
                violations.append(f"{day.label}: slots invalidos {slots}")

        return _result(
            "plan_structure",
            violations,
            ok_msg="estructura semanal completa (7 dias x 4 comidas) y estado coherente",
            fail_msg="estructura del plan o estado del solver inconsistentes",
        )

    def _recalculate_and_check_arithmetic(
        self, plan: WeeklyPlan, by_id: dict[str, FoodItem]
    ) -> tuple[RuleCheckResult, RuleCheckResult, dict[int, NutritionTotals]]:
        catalog_violations: list[str] = []
        arithmetic_violations: list[str] = []
        day_recalc_map: dict[int, NutritionTotals] = {}

        for day in plan.days:
            meal_totals_list: list[NutritionTotals] = []
            for meal in day.meals:
                item_totals_list: list[NutritionTotals] = []
                for item in meal.items:
                    food = by_id.get(item.food_id)
                    if food is None:
                        catalog_violations.append(
                            f"{day.label}/{meal.slot}: alimento inexistente '{item.food_id}'"
                        )
                        item_totals_list.append(item.nutrition)
                        continue
                    expected_item = _nutrition_for_grams(food, item.grams)
                    diff = _max_nutrient_diff(item.nutrition, expected_item)
                    if diff > self._item_tol:
                        arithmetic_violations.append(
                            f"{day.label}/{meal.slot}/{item.food_id}: nutricion declarada "
                            f"difiere del catalogo en {diff:.2f}"
                        )
                    item_totals_list.append(expected_item)

                expected_meal = _sum_totals(item_totals_list)
                meal_diff = _max_nutrient_diff(meal.totals, expected_meal)
                if meal_diff > self._day_tol:
                    arithmetic_violations.append(
                        f"{day.label}/{meal.slot}: totales de comida difieren en {meal_diff:.2f}"
                    )
                meal_totals_list.append(expected_meal)

            expected_day = _sum_totals(meal_totals_list)
            day_recalc_map[day.day_index] = expected_day
            day_diff = _max_nutrient_diff(day.totals, expected_day)
            if day_diff > self._day_tol:
                arithmetic_violations.append(
                    f"{day.label}: totales diarios difieren del recalculo en {day_diff:.2f}"
                )

        expected_weekly = _sum_totals(list(day_recalc_map.values()))
        weekly_diff = _max_nutrient_diff(plan.weekly_totals, expected_weekly)
        if weekly_diff > self._week_tol:
            arithmetic_violations.append(
                f"weekly_totals difiere del recalculo en {weekly_diff:.2f}"
            )

        if plan.days:
            expected_avg = NutritionTotals(
                energy_kcal=round(expected_weekly.energy_kcal / len(plan.days), 2),
                protein_g=round(expected_weekly.protein_g / len(plan.days), 2),
                carbs_g=round(expected_weekly.carbs_g / len(plan.days), 2),
                fat_g=round(expected_weekly.fat_g / len(plan.days), 2),
            )
            avg_diff = _max_nutrient_diff(plan.daily_average, expected_avg)
            if avg_diff > self._day_tol:
                arithmetic_violations.append(
                    f"daily_average difiere del recalculo en {avg_diff:.2f}"
                )

        catalog_rule = _result(
            "catalog_existence",
            catalog_violations,
            ok_msg="todos los alimentos del plan existen en el catalogo",
            fail_msg="se detectaron alimentos fuera del catalogo",
        )
        arithmetic_rule = _result(
            "arithmetic_consistency",
            arithmetic_violations,
            ok_msg="totales declarados coinciden con el recalculo independiente",
            fail_msg="discrepancias aritmeticas entre valores declarados y el catalogo",
        )
        return catalog_rule, arithmetic_rule, day_recalc_map

    def _check_nutrition(
        self,
        plan: WeeklyPlan,
        day_recalc_map: dict[int, NutritionTotals],
    ) -> tuple[RuleCheckResult, list[RuleCheckResult], list[DayNutritionAudit]]:
        targets = plan.profile.targets
        kcal = targets.target_kcal
        if kcal is None:
            msg = "el perfil no define target_kcal para verificar energia y macros"
            energy_fail = RuleCheckResult(
                rule="daily_energy", status="FAIL", message=msg, violations=[msg]
            )
            macro_fails = [
                RuleCheckResult(rule=rule_name, status="FAIL", message=msg, violations=[msg])
                for rule_name, _, _, _ in MACRO_SPECS
            ]
            return energy_fail, macro_fails, []

        kcal_low = kcal * (1.0 - targets.kcal_tolerance_pct) - self._kcal_margin
        kcal_high = kcal * (1.0 + targets.kcal_tolerance_pct) + self._kcal_margin

        energy_violations: list[str] = []
        macro_violations: dict[str, list[str]] = {
            rule_name: [] for rule_name, _, _, _ in MACRO_SPECS
        }
        daily_audit: list[DayNutritionAudit] = []

        for day in sorted(plan.days, key=lambda item: item.day_index):
            recalc = day_recalc_map[day.day_index]
            energy_ok = kcal_low <= recalc.energy_kcal <= kcal_high
            if not energy_ok:
                energy_violations.append(
                    f"{day.label}: {recalc.energy_kcal:.2f} kcal fuera de "
                    f"[{kcal_low:.2f}, {kcal_high:.2f}]"
                )

            all_macros_ok = True
            for rule_name, attribute, factor, radm_key in MACRO_SPECS:
                actual = float(getattr(recalc, attribute))
                target_g: float | None = getattr(targets, attribute)
                if target_g is None:
                    low_pct, high_pct = RADM[radm_key]
                    low = low_pct * kcal / (factor * 100.0) - self._macro_margin
                    high = high_pct * kcal / (factor * 100.0) + self._macro_margin
                    basis = f"RADM {low_pct:.0f}-{high_pct:.0f}%"
                else:
                    tol = targets.macro_tolerance_pct
                    low = target_g * (1.0 - tol) - self._macro_margin
                    high = target_g * (1.0 + tol) + self._macro_margin
                    basis = f"meta {target_g:.1f}g +/-{tol * 100:.0f}%"

                if not (low <= actual <= high):
                    all_macros_ok = False
                    macro_violations[rule_name].append(
                        f"{day.label}: {actual:.2f} g fuera de [{low:.2f}, {high:.2f}] ({basis})"
                    )

            daily_audit.append(
                DayNutritionAudit(
                    day_index=day.day_index,
                    label=day.label,
                    declared=day.totals,
                    recalculated=recalc,
                    energy_within_target=energy_ok,
                    macros_within_target=all_macros_ok,
                )
            )

        energy_rule = _result(
            "daily_energy",
            energy_violations,
            ok_msg=(
                f"energia diaria dentro de {kcal:.0f} kcal "
                f"(+/-{targets.kcal_tolerance_pct * 100:.0f}%, "
                f"margen {self._kcal_margin:.1f} kcal)"
            ),
            fail_msg="incumplimiento de meta energetica diaria",
        )
        macro_rules = [
            _result(
                rule_name,
                macro_violations[rule_name],
                ok_msg=f"{attribute} dentro de tolerancia/RADM en los 7 dias",
                fail_msg=f"incumplimiento en {attribute}",
            )
            for rule_name, attribute, _, _ in MACRO_SPECS
        ]
        return energy_rule, macro_rules, daily_audit

    def _check_exclusions(
        self, plan: WeeklyPlan, by_id: dict[str, FoodItem]
    ) -> RuleCheckResult:
        constraints = plan.profile.constraints
        excluded_categories = set(constraints.excluded_categories)
        excluded_tags = {normalize(tag) for tag in constraints.excluded_tags}
        violations: list[str] = []

        for day in plan.days:
            for meal in day.meals:
                for item in meal.items:
                    food = by_id.get(item.food_id)
                    if food is None:
                        continue
                    if food.category in excluded_categories:
                        violations.append(
                            f"{day.label}/{meal.slot}: '{food.name}' pertenece a categoria "
                            f"excluida '{food.category}'"
                        )
                    matched_tags = sorted(
                        {normalize(tag) for tag in food.tags} & excluded_tags
                    )
                    if matched_tags:
                        violations.append(
                            f"{day.label}/{meal.slot}: '{food.name}' tiene etiqueta(s) "
                            f"excluida(s) {matched_tags}"
                        )
                    for term in constraints.excluded_foods:
                        if matches_term(term, food.name):
                            violations.append(
                                f"{day.label}/{meal.slot}: '{food.name}' coincide con "
                                f"alimento excluido '{term}'"
                            )

        return _result(
            "exclusions",
            violations,
            ok_msg="cero presencia de alimentos, categorias o etiquetas excluidas",
            fail_msg="se detectaron alimentos excluidos en el plan",
        )

    def _check_portions(
        self, plan: WeeklyPlan, by_id: dict[str, FoodItem]
    ) -> RuleCheckResult:
        violations: list[str] = []
        for day in plan.days:
            for meal in day.meals:
                for item in meal.items:
                    food = by_id.get(item.food_id)
                    if food is None:
                        continue
                    bounds = food.portion_bounds_g
                    if (
                        item.grams < bounds.min_g - PORTION_FLOAT_EPSILON
                        or item.grams > bounds.max_g + PORTION_FLOAT_EPSILON
                    ):
                        violations.append(
                            f"{day.label}/{meal.slot}/{food.id}: {item.grams} g fuera de "
                            f"[{bounds.min_g}, {bounds.max_g}] g"
                        )

        return _result(
            "portion_bounds",
            violations,
            ok_msg="todas las porciones respetan los limites min_g/max_g del catalogo",
            fail_msg="porciones fuera de los limites permitidos",
        )

    def _check_meal_slots(
        self, plan: WeeklyPlan, by_id: dict[str, FoodItem]
    ) -> RuleCheckResult:
        violations: list[str] = []
        for day in plan.days:
            for meal in day.meals:
                count = len(meal.items)
                if count < self._min_items or count > self._max_items:
                    violations.append(
                        f"{day.label}/{meal.slot}: {count} alimentos fuera de "
                        f"[{self._min_items}, {self._max_items}]"
                    )
                for item in meal.items:
                    food = by_id.get(item.food_id)
                    if food is None:
                        continue
                    if meal.slot not in food.meal_slots:
                        violations.append(
                            f"{day.label}/{meal.slot}: '{food.name}' no es compatible "
                            f"con {meal.slot}"
                        )

        return _result(
            "meal_slots",
            violations,
            ok_msg="todos los alimentos y conteos por comida son compatibles",
            fail_msg="incompatibilidad de meal_slot o numero de alimentos por comida",
        )

    def _check_weekly_variety(self, plan: WeeklyPlan) -> RuleCheckResult:
        violations: list[str] = []
        weekly_counts: Counter[str] = Counter()

        for day in plan.days:
            day_counts: Counter[str] = Counter(
                item.food_id for meal in day.meals for item in meal.items
            )
            for food_id, count in sorted(day_counts.items()):
                if count > 1:
                    violations.append(
                        f"{day.label}: '{food_id}' aparece {count} veces en el mismo dia"
                    )
            weekly_counts.update(day_counts.keys())

        for food_id, count in sorted(weekly_counts.items()):
            if count > self._max_repetitions:
                violations.append(
                    f"semana: '{food_id}' aparece {count} veces "
                    f"(maximo {self._max_repetitions})"
                )

        return _result(
            "weekly_variety",
            violations,
            ok_msg=f"variedad respetada (<=1/dia y <={self._max_repetitions}/semana)",
            fail_msg="exceso de repeticion diaria o semanal",
        )

    def _check_frequency_limits(
        self, plan: WeeklyPlan, catalog: list[FoodItem]
    ) -> RuleCheckResult:
        violations: list[str] = []
        food_occurrences: Counter[str] = Counter(
            item.food_id
            for day in plan.days
            for meal in day.meals
            for item in meal.items
        )

        for limit in plan.profile.constraints.frequency_limits:
            if limit.kind == "food":
                matched_ids = {
                    food.id for food in catalog if matches_term(limit.target, food.name)
                }
            elif limit.kind == "tag":
                needle = normalize(limit.target)
                matched_ids = {
                    food.id
                    for food in catalog
                    if needle in {normalize(tag) for tag in food.tags}
                }
            else:
                needle = normalize(limit.target)
                matched_ids = {
                    food.id for food in catalog if normalize(food.category) == needle
                }

            total = sum(food_occurrences[food_id] for food_id in matched_ids)
            if total > limit.max_per_week:
                violations.append(
                    f"{limit.kind}='{limit.target}': {total} apariciones semanales "
                    f"superan el limite de {limit.max_per_week}"
                )

        return _result(
            "frequency_limits",
            violations,
            ok_msg="todos los limites de frecuencia semanal se cumplen",
            fail_msg="se excedieron limites de frecuencia semanal",
        )

    def _check_preferences(
        self,
        plan: WeeklyPlan,
        catalog: list[FoodItem],
        warnings: list[str],
    ) -> RuleCheckResult:
        preferences = plan.profile.constraints.preferred_items
        if not preferences:
            return RuleCheckResult(
                rule="preferences",
                status="PASS",
                message="sin preferencias declaradas en el perfil",
            )

        present: set[tuple[str, MealSlot]] = {
            (item.food_id, meal.slot)
            for day in plan.days
            for meal in day.meals
            for item in meal.items
        }
        satisfied = 0
        for rule in preferences:
            matched_foods = [
                food for food in catalog if matches_term(rule.item, food.name)
            ]
            if not matched_foods:
                warnings.append(f"preferencia '{rule.item}' no coincide con el catalogo")
                continue
            found = any(
                (food.id, slot) in present
                for food in matched_foods
                for slot in (
                    (rule.meal_slot,) if rule.meal_slot is not None else food.meal_slots
                )
            )
            if found:
                satisfied += 1
            else:
                warnings.append(
                    f"preferencia blanda '{rule.item}' no fue incluida en el plan"
                )

        return RuleCheckResult(
            rule="preferences",
            status="PASS",
            message=f"preferencias blandas atendidas: {satisfied}/{len(preferences)}",
        )

    # ------------------------------------------------------------ ensamblaje

    def _assemble_report(
        self,
        *,
        plan: WeeklyPlan,
        outcome: VerificationOutcome,
        checks: list[RuleCheckResult],
        daily_audit: list[DayNutritionAudit],
        weekly_recalc: NutritionTotals,
        average_recalc: NutritionTotals,
        warnings: list[str],
    ) -> VerificationReport:
        passed = sum(1 for item in checks if item.status == "PASS")
        failed = sum(1 for item in checks if item.status == "FAIL")
        skipped = sum(1 for item in checks if item.status == "SKIPPED")
        overall: VerificationStatus = "PASS" if failed == 0 else "FAIL"

        return VerificationReport(
            id=f"ver_{secrets.token_hex(6)}",
            plan_id=plan.id,
            verified_at=datetime.now(UTC),
            overall_status=overall,
            outcome=outcome,
            solver_status=plan.solver.status,
            passed_rules=passed,
            failed_rules=failed,
            skipped_rules=skipped,
            checks=checks,
            daily_audit=daily_audit,
            recalculated_weekly_totals=weekly_recalc,
            recalculated_daily_average=average_recalc,
            warnings=warnings,
        )


def _nutrition_for_grams(food: FoodItem, grams: float) -> NutritionTotals:
    factor = grams / 100.0
    per_100 = food.nutrition_per_100g
    return NutritionTotals(
        energy_kcal=round(per_100.energy_kcal * factor, 2),
        protein_g=round(per_100.protein_g * factor, 2),
        carbs_g=round(per_100.carbs_g * factor, 2),
        fat_g=round(per_100.fat_g * factor, 2),
    )


def _zero_totals() -> NutritionTotals:
    return NutritionTotals(energy_kcal=0.0, protein_g=0.0, carbs_g=0.0, fat_g=0.0)


def _sum_totals(items: list[NutritionTotals]) -> NutritionTotals:
    return NutritionTotals(
        energy_kcal=round(sum(item.energy_kcal for item in items), 2),
        protein_g=round(sum(item.protein_g for item in items), 2),
        carbs_g=round(sum(item.carbs_g for item in items), 2),
        fat_g=round(sum(item.fat_g for item in items), 2),
    )


def _max_nutrient_diff(left: NutritionTotals, right: NutritionTotals) -> float:
    return max(
        abs(float(getattr(left, field)) - float(getattr(right, field)))
        for field in NUTRIENT_FIELDS
    )


def _result(
    rule: str, violations: list[str], *, ok_msg: str, fail_msg: str
) -> RuleCheckResult:
    if violations:
        return RuleCheckResult(
            rule=rule, status="FAIL", message=fail_msg, violations=violations
        )
    return RuleCheckResult(rule=rule, status="PASS", message=ok_msg)

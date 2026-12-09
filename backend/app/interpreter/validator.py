"""Validador determinista del perfil interpretado.

No llama a ningun LLM ni inventa datos: solo verifica coherencia energetica,
rangos aceptables de distribucion de macronutrientes (RADM) y el anclaje de los
terminos del usuario contra el catalogo real de alimentos.
"""

from __future__ import annotations

from collections.abc import Sequence

from app.repositories.food_repository import FoodRepository, normalize
from app.schemas.food import FoodItem
from app.schemas.profile import (
    EnergyCheck,
    GroundingReport,
    NutritionProfile,
    ProfileValidationReport,
    RadmCheck,
    ResolvedTerm,
)

# Rangos Aceptables de Distribucion de Macronutrientes para adultos (>= 19 anos),
# expresados como % de la energia total diaria.
# Fuente: VAREN 2018, Tablas 2, 6, 7, 8 y 9 (pp. 16-23).
RADM: dict[str, tuple[float, float]] = {
    "protein": (10.0, 35.0),
    "fat": (20.0, 35.0),
    "carbs": (45.0, 65.0),
}

ENERGY_WARNING_THRESHOLD = 0.20
RADM_SOURCE = "VAREN 2018, Tablas 2, 6, 7, 8 y 9 (pp. 16-23)"


def _energy_check(profile: NutritionProfile) -> EnergyCheck | None:
    targets = profile.targets
    if (
        targets.target_kcal is None
        or targets.protein_g is None
        or targets.carbs_g is None
        or targets.fat_g is None
    ):
        return None
    estimated = 4 * targets.protein_g + 4 * targets.carbs_g + 9 * targets.fat_g
    deviation = abs(estimated - targets.target_kcal) / targets.target_kcal
    return EnergyCheck(
        declared_kcal=targets.target_kcal,
        estimated_kcal=round(estimated, 2),
        deviation_pct=round(deviation * 100, 2),
        within_tolerance=deviation <= ENERGY_WARNING_THRESHOLD,
    )


def _radm_checks(profile: NutritionProfile) -> list[RadmCheck]:
    targets = profile.targets
    if targets.target_kcal is None:
        return []
    grams = {
        "protein": targets.protein_g,
        "fat": targets.fat_g,
        "carbs": targets.carbs_g,
    }
    checks: list[RadmCheck] = []
    for nutrient, amount in grams.items():
        if amount is None:
            continue
        min_pct, max_pct = RADM[nutrient]
        contribution = {"protein": 4.0, "fat": 9.0, "carbs": 4.0}[nutrient] * amount
        pct = contribution / targets.target_kcal * 100
        checks.append(
            RadmCheck(
                nutrient=nutrient,  # type: ignore[arg-type]
                value_pct_energy=round(pct, 2),
                min_pct=min_pct,
                max_pct=max_pct,
                within_range=min_pct <= pct <= max_pct,
            )
        )
    return checks


def _resolve_term(term: str, foods: Sequence[FoodItem]) -> ResolvedTerm:
    needle = normalize(term)
    ids: list[str] = []
    for item in foods:
        if needle and needle in normalize(item.name):
            ids.append(item.id)
    return ResolvedTerm(term=term, food_ids=ids[:10], ambiguous=len(ids) > 1)


def _grounding(profile: NutritionProfile, repository: FoodRepository) -> GroundingReport:
    foods = list(repository.list(limit=None))
    terms: list[str] = []
    seen: set[str] = set()
    candidates = [*profile.constraints.excluded_foods]
    candidates.extend(rule.item for rule in profile.constraints.preferred_items)
    for term in candidates:
        key = term.strip().lower()
        if key and key not in seen:
            seen.add(key)
            terms.append(term.strip())

    resolved: list[ResolvedTerm] = []
    unresolved: list[str] = []
    for term in terms:
        result = _resolve_term(term, foods)
        if result.food_ids:
            resolved.append(result)
        else:
            unresolved.append(term)
    return GroundingReport(resolved=resolved, unresolved=unresolved)


def validate_profile(
    profile: NutritionProfile,
    repository: FoodRepository,
) -> ProfileValidationReport:
    """Construye el reporte de validacion sin modificar el perfil recibido."""
    errors: list[str] = []
    warnings: list[str] = []

    missing: list[str] = list(dict.fromkeys(profile.signals.missing_fields))
    if profile.targets.target_kcal is None:
        errors.append("target_kcal es obligatorio para optimizar")
        if "target_kcal" not in missing:
            missing.append("target_kcal")

    energy = _energy_check(profile)
    if energy is None:
        warnings.append(
            "no se puede verificar la energia: faltan macros o kcal objetivo"
        )
    elif not energy.within_tolerance:
        warnings.append(
            "macros y energia difieren en "
            f"{energy.deviation_pct:.1f}% (umbral {ENERGY_WARNING_THRESHOLD:.0%}); "
            "se conserva el valor declarado"
        )

    radm = _radm_checks(profile)
    for check in radm:
        if not check.within_range:
            warnings.append(
                f"{check.nutrient} aporta {check.value_pct_energy:.1f}% E, "
                f"fuera del RADM {check.min_pct:.0f}-{check.max_pct:.0f}% "
                f"({RADM_SOURCE})"
            )

    grounding = _grounding(profile, repository)
    for item in grounding.resolved:
        if item.ambiguous:
            warnings.append(
                f"'{item.term}' es ambiguo en el catalogo "
                f"({len(item.food_ids)} coincidencias); requiere revision humana"
            )
    for term in grounding.unresolved:
        warnings.append(f"'{term}' no coincide con ningun alimento del catalogo")

    for ambiguity in profile.signals.ambiguities:
        warnings.append(f"ambiguedad en '{ambiguity.fragment}': {ambiguity.reason}")
    for conflict in profile.signals.detected_conflicts:
        warnings.append(f"conflicto detectado: {conflict}")

    ready = (
        profile.targets.target_kcal is not None
        and not errors
        and not profile.signals.ambiguities
    )

    return ProfileValidationReport(
        ready_for_optimization=ready,
        missing_fields=missing,
        energy=energy,
        radm=radm,
        grounding=grounding,
        errors=errors,
        warnings=warnings,
    )

from app.core.config import settings
from app.interpreter.validator import validate_profile
from app.repositories.food_repository import JsonFoodRepository
from app.schemas.profile import (
    AmbiguityItem,
    NutritionConstraints,
    NutritionProfile,
    NutritionTargets,
    PreferredRule,
    SemanticSignals,
)


def repository() -> JsonFoodRepository:
    return JsonFoodRepository(settings.catalog_path)


def make_profile(
    *,
    target_kcal: float | None = 2000,
    protein_g: float | None = 100,
    carbs_g: float | None = 250,
    fat_g: float | None = 67,
    excluded_foods: list[str] | None = None,
    preferred_items: list[PreferredRule] | None = None,
    ambiguities: list[AmbiguityItem] | None = None,
    missing_fields: list[str] | None = None,
) -> NutritionProfile:
    return NutritionProfile(
        targets=NutritionTargets(
            target_kcal=target_kcal,
            protein_g=protein_g,
            carbs_g=carbs_g,
            fat_g=fat_g,
        ),
        constraints=NutritionConstraints(
            excluded_foods=excluded_foods or [],
            preferred_items=preferred_items or [],
        ),
        signals=SemanticSignals(
            ambiguities=ambiguities or [],
            missing_fields=missing_fields or [],
        ),
    )


def test_perfil_completo_esta_listo_para_optimizar() -> None:
    report = validate_profile(make_profile(), repository())
    assert report.ready_for_optimization is True
    assert report.errors == []
    assert report.energy is not None
    assert report.energy.within_tolerance is True
    assert all(check.within_range for check in report.radm)


def test_sin_kcal_no_esta_listo_y_reporta_faltante() -> None:
    report = validate_profile(make_profile(target_kcal=None), repository())
    assert report.ready_for_optimization is False
    assert report.energy is None
    assert any("target_kcal" in error for error in report.errors)
    assert "target_kcal" in report.missing_fields


def test_macros_fuera_de_radm_generan_advertencia_no_rechazo() -> None:
    report = validate_profile(
        make_profile(protein_g=200, carbs_g=100, fat_g=50), repository()
    )
    assert report.ready_for_optimization is True
    warned = [warning for warning in report.warnings if "RADM" in warning]
    assert any("protein" in warning for warning in warned)
    assert any("carbs" in warning for warning in warned)


def test_incoherencia_energetica_es_advertencia() -> None:
    report = validate_profile(
        make_profile(target_kcal=1000, protein_g=100, carbs_g=100, fat_g=100),
        repository(),
    )
    assert report.energy is not None
    assert report.energy.within_tolerance is False
    assert any("difieren" in warning for warning in report.warnings)


def test_grounding_detecta_ambiguos_y_no_resueltos() -> None:
    report = validate_profile(
        make_profile(
            excluded_foods=["pollo", "alimento inexistente xyz"],
            preferred_items=[PreferredRule(item="lentejas")],
        ),
        repository(),
    )
    resolved = {item.term: item for item in report.grounding.resolved}
    assert resolved["pollo"].ambiguous is True
    assert len(resolved["pollo"].food_ids) > 1
    assert resolved["lentejas"].ambiguous is False
    assert "alimento inexistente xyz" in report.grounding.unresolved


def test_validacion_no_muta_el_perfil() -> None:
    profile = make_profile(excluded_foods=["pollo"])
    before = profile.model_dump()
    validate_profile(profile, repository())
    assert profile.model_dump() == before


def test_ambiguedades_exigen_revision_humana() -> None:
    report = validate_profile(
        make_profile(
            ambiguities=[
                AmbiguityItem(fragment="pollo", reason="corte no especificado")
            ]
        ),
        repository(),
    )
    assert report.ready_for_optimization is False
    assert any("ambiguedad" in warning.lower() for warning in report.warnings)

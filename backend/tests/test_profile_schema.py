import pytest
from pydantic import ValidationError

from app.schemas.profile import LLMProfileDraft, NutritionProfile, clean_number


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("2000 kcal", 2000.0),
        ("2.000 kcal", 2000.0),
        ("2,5 g", 2.5),
        ("1.234,5", 1234.5),
        ("250", 250.0),
        (2000, 2000.0),
        (None, None),
    ],
)
def test_normalizacion_de_numeros(raw: object, expected: float | None) -> None:
    assert clean_number(raw) == expected


def test_borrador_tolera_campos_extra_y_numeros_como_texto() -> None:
    draft = LLMProfileDraft.model_validate(
        {
            "target_kcal": "2000 kcal",
            "protein_g": "100 g",
            "carbs_g": 250,
            "fat_g": "67 gramos",
            "excluded_categories": ["carne"],
            "excluded_foods": ["pollo", "  "],
            "campo_desconocido": "se ignora",
        }
    )
    assert draft.target_kcal == 2000
    assert draft.fat_g == 67
    assert draft.excluded_foods == ["pollo"]


def test_borrador_a_perfil_no_inventa_faltantes() -> None:
    profile = LLMProfileDraft.model_validate({"target_kcal": 1800}).to_profile()
    assert isinstance(profile, NutritionProfile)
    assert profile.targets.target_kcal == 1800
    assert profile.targets.protein_g is None
    assert profile.targets.carbs_g is None
    assert profile.targets.fat_g is None


def test_perfil_canonico_es_inmutable() -> None:
    profile = LLMProfileDraft(target_kcal=2000).to_profile()
    with pytest.raises(ValidationError):
        profile.targets.target_kcal = 1800


def test_kcal_fuera_de_rango_es_rechazada() -> None:
    with pytest.raises(ValidationError):
        LLMProfileDraft(target_kcal=9000).to_profile()


def test_valores_no_positivos_se_tratan_como_faltantes() -> None:
    draft = LLMProfileDraft(target_kcal=0, protein_g=-5)
    assert draft.target_kcal is None
    assert draft.protein_g is None
    assert "target_kcal" in draft.missing_fields
    assert "protein_g" in draft.missing_fields
    assert any("no positivo" in conflict for conflict in draft.detected_conflicts)

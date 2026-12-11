from typing import Any

import pytest
from pydantic import ValidationError

from app.core.config import Settings


def build_settings(**overrides: Any) -> Settings:
    return Settings(**overrides)


def test_lista_separada_por_comas() -> None:
    settings = build_settings(
        gemini_models="gemini-2.5-flash, gemini-2.5-pro",
        gemini_default_model="gemini-2.5-pro",
    )
    assert settings.models_for("gemini") == ["gemini-2.5-flash", "gemini-2.5-pro"]
    assert settings.default_model_for("gemini") == "gemini-2.5-pro"


def test_default_toma_el_primer_modelo() -> None:
    settings = build_settings(
        openrouter_models="openrouter/free,google/gemma-4-31b-it:free",
        openrouter_default_model=None,
    )
    assert settings.default_model_for("openrouter") == "openrouter/free"


def test_duplicados_se_eliminan_conservando_orden() -> None:
    settings = build_settings(gemini_models="a,b,a,c,b")
    assert settings.models_for("gemini") == ["a", "b", "c"]


def test_default_debe_estar_en_la_lista() -> None:
    with pytest.raises(ValidationError):
        build_settings(gemini_models="a,b", gemini_default_model="c")


def test_lista_vacia_es_error_de_arranque() -> None:
    with pytest.raises(ValidationError):
        build_settings(gemini_models="")


def test_api_key_vacia_equivale_a_no_configurado() -> None:
    settings = build_settings(gemini_api_key="   ")
    assert settings.api_key_for("gemini") is None
    assert settings.is_configured("gemini") is False


def test_hash_de_modelos_es_estable_ante_el_orden() -> None:
    first = build_settings(gemini_models="a,b,c")
    second = build_settings(gemini_models="c,b,a")
    assert first.models_snapshot_hash("gemini") == second.models_snapshot_hash("gemini")


def test_rutas_relativas_se_resuelven_desde_la_raiz_del_proyecto() -> None:
    settings = build_settings(
        catalog_path="data/catalog.json", requests_path="data/requests"
    )
    assert settings.catalog_path.is_absolute()
    assert settings.catalog_path.name == "catalog.json"
    assert settings.requests_path.is_absolute()


def test_cors_origins_acepta_csv_y_elimina_duplicados() -> None:
    settings = build_settings(
        cors_origins="https://app.example.com, http://localhost:5173, https://app.example.com"
    )
    assert settings.cors_origins == ["https://app.example.com", "http://localhost:5173"]
    assert settings.storage_backend == "json"

import pytest

from app.core.config import Settings
from app.interpreter.errors import LLMConfigurationError, LLMResponseError
from app.interpreter.gemini_adapter import GeminiAdapter
from app.interpreter.parsing import extract_json


def settings_without_key() -> Settings:
    return Settings(gemini_api_key=None)


def test_sin_api_key_es_error_de_configuracion() -> None:
    with pytest.raises(LLMConfigurationError):
        GeminiAdapter(settings_without_key(), "gemini-2.5-flash")


def test_extrae_json_puro() -> None:
    assert extract_json('{"target_kcal": 2000}') == {"target_kcal": 2000}


def test_extrae_json_con_texto_alrededor() -> None:
    raw = 'Aqui esta: {"target_kcal": 2000} Espero que sirva.'
    assert extract_json(raw) == {"target_kcal": 2000}


def test_json_invalido_lanza_error() -> None:
    with pytest.raises(LLMResponseError):
        extract_json("no hay objeto")

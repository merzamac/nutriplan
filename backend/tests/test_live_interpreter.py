"""Pruebas reales contra los proveedores LLM. Se excluyen por defecto.

Ejecutar con: uv run pytest -m live
"""

from __future__ import annotations

import asyncio

import pytest

from app.core.config import settings
from app.interpreter.factory import SettingsInterpreterFactory

pytestmark = pytest.mark.live

CASE_TEXT = "Necesito un plan semanal de 2000 kcal al dia, sin pescado."


@pytest.mark.parametrize("provider", ["gemini", "openrouter"])
def test_proveedor_configurado_interpreta(provider: str) -> None:
    if not settings.is_configured(provider):  # type: ignore[arg-type]
        pytest.skip(f"{provider} sin API key configurada")
    factory = SettingsInterpreterFactory(settings)
    interpreter = factory.create(provider, None)  # type: ignore[arg-type]
    result = asyncio.run(interpreter.interpret(CASE_TEXT))
    assert result.draft.target_kcal is not None
    assert result.raw_response

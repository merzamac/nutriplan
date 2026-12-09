"""Construccion de adaptadores LLM a partir de la configuracion."""

from __future__ import annotations

from typing import Protocol

from app.core.config import Settings
from app.interpreter.base import Interpreter
from app.interpreter.errors import LLMModelNotAllowedError
from app.interpreter.gemini_adapter import GeminiAdapter
from app.interpreter.openrouter_adapter import OpenRouterAdapter
from app.schemas.profile import Provider


class InterpreterFactory(Protocol):
    def create(self, provider: Provider, model: str | None = None) -> Interpreter: ...


class SettingsInterpreterFactory:
    """Crea adaptadores validando el modelo contra la lista blanca."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def create(self, provider: Provider, model: str | None = None) -> Interpreter:
        allowed = self._settings.models_for(provider)
        resolved = model or self._settings.default_model_for(provider)
        if resolved not in allowed:
            raise LLMModelNotAllowedError(provider, resolved, allowed)
        if provider == "gemini":
            return GeminiAdapter(self._settings, resolved)
        return OpenRouterAdapter(self._settings, resolved)

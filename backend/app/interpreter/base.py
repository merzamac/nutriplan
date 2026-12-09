"""Contratos internos de los adaptadores LLM."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from app.schemas.profile import (
    LLMProfileDraft,
    Provider,
    StructuredOutputMode,
    TokenUsage,
)


@dataclass(frozen=True)
class InterpreterResult:
    """Resultado crudo de un adaptador, listo para auditar."""

    draft: LLMProfileDraft
    provider: Provider
    requested_model: str
    resolved_model: str | None
    prompt_version: str
    temperature: float
    structured_output_mode: StructuredOutputMode
    latency_ms: int
    token_usage: TokenUsage
    models_snapshot_hash: str
    raw_response: str


class Interpreter(Protocol):
    """Protocolo que implementa cada proveedor LLM."""

    provider: Provider
    model: str

    async def interpret(self, raw_text: str) -> InterpreterResult: ...

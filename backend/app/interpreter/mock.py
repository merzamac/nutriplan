"""Interprete falso para desarrollo y pruebas sin red."""

from __future__ import annotations

import json

from app.interpreter.base import InterpreterResult
from app.interpreter.prompts import PROMPT_VERSION
from app.schemas.profile import LLMProfileDraft, Provider, TokenUsage


class MockInterpreter:
    """Devuelve un borrador fijo y auditable, sin llamar a ningun proveedor."""

    def __init__(
        self,
        *,
        draft: LLMProfileDraft | None = None,
        provider: Provider = "gemini",
        model: str = "mock",
    ) -> None:
        self.provider = provider
        self.model = model
        self._draft = draft or LLMProfileDraft(
            target_kcal=2000,
            protein_g=100,
            carbs_g=250,
            fat_g=67,
        )

    async def interpret(self, raw_text: str) -> InterpreterResult:
        draft = self._draft.model_copy(deep=True)
        return InterpreterResult(
            draft=draft,
            provider=self.provider,
            requested_model=self.model,
            resolved_model=self.model,
            prompt_version=PROMPT_VERSION,
            temperature=0.0,
            structured_output_mode="json_schema",
            latency_ms=0,
            token_usage=TokenUsage(),
            models_snapshot_hash="mock",
            raw_response=json.dumps(draft.model_dump(), ensure_ascii=False),
        )

"""Adaptador de Google Gemini usando el SDK oficial `google-genai`."""

from __future__ import annotations

import time
from typing import Any

from app.core.config import Settings
from app.interpreter.base import InterpreterResult
from app.interpreter.errors import (
    LLMConfigurationError,
    LLMProviderError,
    LLMResponseError,
    LLMTimeoutError,
)
from app.interpreter.parsing import extract_json
from app.interpreter.prompts import (
    PROMPT_VERSION,
    SYSTEM_PROMPT,
    build_user_prompt,
    response_json_schema,
)
from app.schemas.profile import LLMProfileDraft, Provider, StructuredOutputMode, TokenUsage


class GeminiAdapter:
    provider: Provider = "gemini"

    def __init__(self, settings: Settings, model: str) -> None:
        api_key = settings.api_key_for("gemini")
        if api_key is None:
            raise LLMConfigurationError(
                "GEMINI_API_KEY no esta configurada; el proveedor no puede usarse"
            )
        self.model = model
        self._api_key = api_key
        self._timeout = settings.llm_timeout_sec
        self._max_output_tokens = settings.llm_max_output_tokens
        self._models_snapshot_hash = settings.models_snapshot_hash("gemini")

    async def interpret(self, raw_text: str) -> InterpreterResult:
        started = time.perf_counter()
        modes: tuple[StructuredOutputMode, ...] = ("json_schema", "json_object")
        last_error: Exception | None = None

        for index, mode in enumerate(modes):
            try:
                response = await self._generate(raw_text, mode)
            except LLMConfigurationError:
                raise
            except Exception as error:  # noqa: BLE001 - se traduce a error de dominio
                last_error = error
                if index < len(modes) - 1:
                    continue
                raise _translate_error(error, self._timeout) from error

            raw_text_response = getattr(response, "text", None) or ""
            try:
                data = extract_json(raw_text_response)
                draft = LLMProfileDraft.model_validate(data)
            except (ValueError, LLMResponseError) as error:
                last_error = error
                if index < len(modes) - 1:
                    continue
                raise LLMResponseError(
                    "Gemini devolvio una respuesta no interpretable",
                    raw_response=raw_text_response,
                ) from error

            latency_ms = int((time.perf_counter() - started) * 1000)
            return InterpreterResult(
                draft=draft,
                provider=self.provider,
                requested_model=self.model,
                resolved_model=str(getattr(response, "model_version", None) or self.model),
                prompt_version=PROMPT_VERSION,
                temperature=0.0,
                structured_output_mode=mode,
                latency_ms=latency_ms,
                token_usage=_token_usage(response),
                models_snapshot_hash=self._models_snapshot_hash,
                raw_response=raw_text_response,
            )

        raise LLMResponseError(
            f"Gemini no devolvio una respuesta valida: {last_error}"
        )

    async def _generate(self, raw_text: str, mode: StructuredOutputMode) -> Any:
        try:
            from google import genai
            from google.genai import types
        except ImportError as error:  # pragma: no cover - depende del entorno
            raise LLMConfigurationError(
                "el paquete google-genai no esta instalado; ejecuta `uv sync`"
            ) from error

        client = genai.Client(api_key=self._api_key)
        config_kwargs: dict[str, Any] = {
            "system_instruction": SYSTEM_PROMPT,
            "temperature": 0.0,
            "max_output_tokens": self._max_output_tokens,
            "response_mime_type": "application/json",
        }
        if mode == "json_schema":
            config_kwargs["response_schema"] = response_json_schema()
        config = types.GenerateContentConfig(**config_kwargs)
        return await client.aio.models.generate_content(
            model=self.model,
            contents=build_user_prompt(raw_text),
            config=config,
        )


def _translate_error(error: Exception, timeout: int) -> Exception:
    text = str(error).lower()
    if "timeout" in text or "deadline" in text:
        return LLMTimeoutError(f"Gemini no respondio en {timeout} segundos")
    return LLMProviderError("gemini", 502, f"error del proveedor: {error}")


def _token_usage(response: Any) -> TokenUsage:
    usage = getattr(response, "usage_metadata", None)
    if usage is None:
        return TokenUsage()
    return TokenUsage(
        prompt_tokens=int(getattr(usage, "prompt_token_count", 0) or 0),
        completion_tokens=int(getattr(usage, "candidates_token_count", 0) or 0),
        total_tokens=int(getattr(usage, "total_token_count", 0) or 0),
    )

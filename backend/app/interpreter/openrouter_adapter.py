"""Adaptador de OpenRouter (API compatible con OpenAI)."""

from __future__ import annotations

import time
from typing import Any

import httpx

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

_ENDPOINT = "https://openrouter.ai/api/v1/chat/completions"
_FALLBACK_STATUS = {400, 404, 422}


class OpenRouterAdapter:
    provider: Provider = "openrouter"

    def __init__(
        self,
        settings: Settings,
        model: str,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        api_key = settings.api_key_for("openrouter")
        if api_key is None:
            raise LLMConfigurationError(
                "OPENROUTER_API_KEY no esta configurada; el proveedor no puede usarse"
            )
        self.model = model
        self._api_key = api_key
        self._timeout = settings.llm_timeout_sec
        self._max_output_tokens = settings.llm_max_output_tokens
        self._models_snapshot_hash = settings.models_snapshot_hash("openrouter")
        self._app_name = settings.openrouter_app_name
        self._transport = transport

    def _payload(self, raw_text: str, mode: StructuredOutputMode) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": build_user_prompt(raw_text)},
            ],
            "temperature": 0.0,
            "max_tokens": self._max_output_tokens,
        }
        if mode == "json_schema":
            payload["response_format"] = {
                "type": "json_schema",
                "json_schema": {
                    "name": "nutrition_profile",
                    "strict": False,
                    "schema": response_json_schema(),
                },
            }
        elif mode == "json_object":
            payload["response_format"] = {"type": "json_object"}
        return payload

    async def _post(self, payload: dict[str, Any]) -> httpx.Response:
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": "https://nutriplan.local",
            "X-Title": self._app_name,
        }
        try:
            async with httpx.AsyncClient(
                timeout=self._timeout, transport=self._transport
            ) as client:
                return await client.post(_ENDPOINT, json=payload, headers=headers)
        except httpx.TimeoutException as error:
            raise LLMTimeoutError(
                f"OpenRouter no respondio en {self._timeout} segundos"
            ) from error
        except httpx.HTTPError as error:
            raise LLMProviderError(
                "openrouter", 502, f"error de conexion: {error}"
            ) from error

    async def interpret(self, raw_text: str) -> InterpreterResult:
        modes: tuple[StructuredOutputMode, ...] = ("json_schema", "json_object", "text")
        last_raw = ""
        started = time.perf_counter()
        last_error: LLMResponseError | None = None

        for index, mode in enumerate(modes):
            response = await self._post(self._payload(raw_text, mode))
            last_raw = response.text
            if response.status_code == 429:
                retry_after = _parse_retry_after(response)
                raise LLMProviderError(
                    "openrouter",
                    429,
                    "limite de peticiones alcanzado",
                    retry_after=retry_after,
                )
            if response.status_code in _FALLBACK_STATUS and index < len(modes) - 1:
                continue
            if response.status_code >= 400:
                raise LLMProviderError(
                    "openrouter", response.status_code, response.text[:500]
                )
            try:
                payload = response.json()
                raw_content = _response_content(payload)
                data = extract_json(raw_content)
                draft = LLMProfileDraft.model_validate(data)
            except (ValueError, LLMResponseError) as error:
                last_error = (
                    error
                    if isinstance(error, LLMResponseError)
                    else LLMResponseError(str(error), raw_response=last_raw)
                )
                if index < len(modes) - 1:
                    continue
                raise last_error from error
            latency_ms = int((time.perf_counter() - started) * 1000)
            return InterpreterResult(
                draft=draft,
                provider=self.provider,
                requested_model=self.model,
                resolved_model=_resolved_model(payload, self.model),
                prompt_version=PROMPT_VERSION,
                temperature=0.0,
                structured_output_mode=mode,
                latency_ms=latency_ms,
                token_usage=_token_usage(payload),
                models_snapshot_hash=self._models_snapshot_hash,
                raw_response=raw_content or last_raw,
            )

        raise last_error or LLMResponseError(
            "respuesta invalida de OpenRouter", raw_response=last_raw
        )


def _response_content(payload: dict[str, Any]) -> str:
    choices = payload.get("choices")
    if not isinstance(choices, list) or not choices:
        raise LLMResponseError("la respuesta no contiene 'choices'", raw_response=str(payload))
    message = choices[0].get("message", {})
    content = message.get("content")
    if not isinstance(content, str) or not content.strip():
        raise LLMResponseError("la respuesta no contiene contenido", raw_response=str(payload))
    return content


def _resolved_model(payload: dict[str, Any], fallback: str) -> str:
    model = payload.get("model")
    return model if isinstance(model, str) and model else fallback


def _token_usage(payload: dict[str, Any]) -> TokenUsage:
    usage = payload.get("usage")
    if not isinstance(usage, dict):
        return TokenUsage()
    return TokenUsage(
        prompt_tokens=int(usage.get("prompt_tokens") or 0),
        completion_tokens=int(usage.get("completion_tokens") or 0),
        total_tokens=int(usage.get("total_tokens") or 0),
    )


def _parse_retry_after(response: httpx.Response) -> float | None:
    value = response.headers.get("retry-after")
    if value is None:
        return None
    try:
        return float(value)
    except ValueError:
        return None

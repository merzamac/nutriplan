import asyncio
import json
from typing import Any

import httpx
import pytest

from app.core.config import Settings
from app.interpreter.errors import (
    LLMConfigurationError,
    LLMProviderError,
    LLMResponseError,
)
from app.interpreter.openrouter_adapter import OpenRouterAdapter


def build_settings(**overrides: Any) -> Settings:
    defaults: dict[str, Any] = {
        "openrouter_api_key": "test-key",
        "openrouter_models": "test-model",
        "openrouter_default_model": "test-model",
    }
    defaults.update(overrides)
    return Settings(**defaults)


def adapter(
    handler: Any, **overrides: Any
) -> OpenRouterAdapter:
    return OpenRouterAdapter(
        build_settings(**overrides),
        "test-model",
        transport=httpx.MockTransport(handler),
    )


def test_respuesta_con_bloque_markdown() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        assert body["response_format"]["type"] == "json_schema"
        content = '```json\n{"target_kcal": "2000 kcal", "protein_g": "100 g"}\n```'
        return httpx.Response(
            200,
            json={
                "model": "resolved/model",
                "choices": [{"message": {"content": content}}],
                "usage": {
                    "prompt_tokens": 11,
                    "completion_tokens": 22,
                    "total_tokens": 33,
                },
            },
        )

    result = asyncio.run(adapter(handler).interpret("Necesito 2000 kcal"))
    assert result.draft.target_kcal == 2000
    assert result.draft.protein_g == 100
    assert result.resolved_model == "resolved/model"
    assert result.structured_output_mode == "json_schema"
    assert result.token_usage.total_tokens == 33


def test_fallback_a_json_object_si_el_modelo_no_soporta_esquema() -> None:
    seen: list[str] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        mode = body.get("response_format", {}).get("type", "text")
        seen.append(mode)
        if len(seen) == 1:
            return httpx.Response(400, json={"error": "response_format no soportado"})
        return httpx.Response(
            200,
            json={
                "choices": [
                    {"message": {"content": '{"target_kcal": 1800}'}}
                ]
            },
        )

    result = asyncio.run(adapter(handler).interpret("Necesito 1800 kcal"))
    assert seen == ["json_schema", "json_object"]
    assert result.structured_output_mode == "json_object"
    assert result.draft.target_kcal == 1800


def test_429_se_propaga_con_retry_after() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, headers={"retry-after": "12"}, json={"error": "rate"})

    with pytest.raises(LLMProviderError) as captured:
        asyncio.run(adapter(handler).interpret("Necesito un plan"))
    assert captured.value.status_code == 429
    assert captured.value.retry_after == 12.0


def test_respuesta_no_json_agota_los_intentos() -> None:
    calls = 0

    async def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(
            200, json={"choices": [{"message": {"content": "sin json"}}]}
        )

    with pytest.raises(LLMResponseError):
        asyncio.run(adapter(handler).interpret("Necesito un plan"))
    assert calls == 3


def test_sin_api_key_es_error_de_configuracion() -> None:
    with pytest.raises(LLMConfigurationError):
        OpenRouterAdapter(
            build_settings(openrouter_api_key=""),
            "test-model",
        )

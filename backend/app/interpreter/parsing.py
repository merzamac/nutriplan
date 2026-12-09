"""Extraccion tolerante de JSON a partir de respuestas de modelos abiertos."""

from __future__ import annotations

import json
import re

from app.interpreter.errors import LLMResponseError

_FENCE = re.compile(r"```(?:json)?\s*(.*?)```", re.DOTALL | re.IGNORECASE)


def extract_json(raw_response: str) -> dict[str, object]:
    """Devuelve el primer objeto JSON encontrado en la respuesta.

    Acepta JSON puro, JSON envuelto en bloques markdown y JSON con texto
    alrededor. Si no encuentra un objeto valido lanza `LLMResponseError`.
    """
    text = raw_response.strip()
    if not text:
        raise LLMResponseError("respuesta vacia del proveedor", raw_response=raw_response)

    candidates: list[str] = [text]
    fenced = _FENCE.search(text)
    if fenced:
        candidates.insert(0, fenced.group(1).strip())

    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end > start:
        candidates.append(text[start : end + 1])

    for candidate in candidates:
        try:
            payload = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        if isinstance(payload, dict):
            return payload

    raise LLMResponseError(
        "la respuesta del proveedor no contiene un objeto JSON valido",
        raw_response=raw_response,
    )

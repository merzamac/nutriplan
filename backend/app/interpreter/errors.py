"""Errores del interprete, mapeables a respuestas HTTP en la API."""

from __future__ import annotations


class LLMError(Exception):
    """Error base del subsistema de interpretacion."""


class LLMConfigurationError(LLMError):
    """El proveedor no tiene API key o no esta configurado (HTTP 503)."""


class LLMModelNotAllowedError(LLMError):
    """El modelo pedido no esta en la lista blanca configurada (HTTP 422)."""

    def __init__(self, provider: str, model: str, allowed: list[str]) -> None:
        self.provider = provider
        self.model = model
        self.allowed = allowed
        super().__init__(
            f"modelo {model!r} no permitido para {provider}; "
            f"modelos disponibles: {', '.join(allowed)}"
        )


class LLMProviderError(LLMError):
    """El proveedor respondio con un error HTTP."""

    def __init__(
        self,
        provider: str,
        status_code: int,
        message: str,
        *,
        retry_after: float | None = None,
    ) -> None:
        self.provider = provider
        self.status_code = status_code
        self.retry_after = retry_after
        super().__init__(f"{provider} respondio {status_code}: {message}")


class LLMTimeoutError(LLMError):
    """El proveedor no respondio dentro del limite (HTTP 504)."""


class LLMResponseError(LLMError):
    """La respuesta no es JSON parseable o no cumple el contrato (HTTP 422)."""

    def __init__(self, message: str, *, raw_response: str = "") -> None:
        self.raw_response = raw_response
        super().__init__(message)

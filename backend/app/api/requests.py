"""Endpoints del interprete de solicitudes (Fase 2)."""

from __future__ import annotations

import secrets
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import ValidationError

from app.api.deps import (
    get_food_repository,
    get_interpreter_factory,
    get_request_repository,
    get_settings,
)
from app.core.config import Settings
from app.interpreter.base import InterpreterResult
from app.interpreter.errors import (
    LLMConfigurationError,
    LLMError,
    LLMModelNotAllowedError,
    LLMProviderError,
    LLMResponseError,
    LLMTimeoutError,
)
from app.interpreter.factory import InterpreterFactory
from app.interpreter.validator import validate_profile
from app.repositories.food_repository import FoodRepository
from app.repositories.request_repository import RequestRepository
from app.schemas.profile import (
    ConfirmRequest,
    DietRequestDocument,
    InterpretRequest,
    LLMAudit,
    ModelOption,
    ModelsResponse,
    Provider,
    ProviderModels,
)

router = APIRouter(prefix="/requests", tags=["solicitudes"])

SettingsDep = Annotated[Settings, Depends(get_settings)]
FactoryDep = Annotated[InterpreterFactory, Depends(get_interpreter_factory)]
RequestRepositoryDep = Annotated[RequestRepository, Depends(get_request_repository)]
FoodRepositoryDep = Annotated[FoodRepository, Depends(get_food_repository)]


def _new_request_id() -> str:
    return f"req_{secrets.token_hex(6)}"


def _http_error(error: LLMError) -> HTTPException:
    if isinstance(error, LLMModelNotAllowedError):
        return HTTPException(
            status_code=422,
            detail={"message": str(error), "allowed_models": error.allowed},
        )
    if isinstance(error, LLMConfigurationError):
        return HTTPException(status_code=503, detail=str(error))
    if isinstance(error, LLMTimeoutError):
        return HTTPException(status_code=504, detail=str(error))
    if isinstance(error, LLMResponseError):
        return HTTPException(
            status_code=422,
            detail={
                "message": str(error),
                "raw_response": error.raw_response[:2000],
            },
        )
    if isinstance(error, LLMProviderError):
        if error.status_code == 429:
            headers = (
                {"Retry-After": str(int(error.retry_after))}
                if error.retry_after is not None
                else None
            )
            return HTTPException(status_code=429, detail=str(error), headers=headers)
        return HTTPException(status_code=502, detail=str(error))
    return HTTPException(status_code=500, detail=str(error))


def _audit(result: InterpreterResult) -> LLMAudit:
    return LLMAudit(
        provider=result.provider,
        requested_model=result.requested_model,
        resolved_model=result.resolved_model,
        prompt_version=result.prompt_version,
        temperature=result.temperature,
        structured_output_mode=result.structured_output_mode,
        latency_ms=result.latency_ms,
        token_usage=result.token_usage,
        models_snapshot_hash=result.models_snapshot_hash,
        raw_response=result.raw_response[:20000],
    )


@router.get("/models", response_model=ModelsResponse)
def list_models(config: SettingsDep) -> ModelsResponse:
    providers: list[ProviderModels] = []
    for provider in ("gemini", "openrouter"):
        typed: Provider = provider
        default_model = config.default_model_for(typed)
        providers.append(
            ProviderModels(
                provider=typed,
                configured=config.is_configured(typed),
                default_model=default_model,
                models=[
                    ModelOption(id=model, default=model == default_model)
                    for model in config.models_for(typed)
                ],
            )
        )
    return ModelsResponse(default_provider=config.llm_provider, providers=providers)


@router.post("/interpret", response_model=DietRequestDocument, status_code=201)
async def interpret_request(
    payload: InterpretRequest,
    factory: FactoryDep,
    repository: RequestRepositoryDep,
    foods: FoodRepositoryDep,
    config: SettingsDep,
) -> DietRequestDocument:
    if len(payload.raw_text) > config.max_request_chars:
        raise HTTPException(
            status_code=413,
            detail=f"la solicitud excede {config.max_request_chars} caracteres",
        )

    provider: Provider = payload.provider or config.llm_provider
    try:
        interpreter = factory.create(provider, payload.model)
        result = await interpreter.interpret(payload.raw_text)
    except LLMError as error:
        raise _http_error(error) from error

    try:
        profile = result.draft.to_profile()
    except ValidationError as error:
        details = [
            f"{'.'.join(str(part) for part in item['loc'])}: {item['msg']}"
            for item in error.errors()
        ]
        raise HTTPException(
            status_code=422,
            detail={
                "message": "el perfil interpretado no cumple el contrato canonico",
                "errors": details,
            },
        ) from error
    report = validate_profile(profile, foods)
    document = DietRequestDocument(
        id=_new_request_id(),
        created_at=datetime.now(UTC),
        raw_text=payload.raw_text,
        interpreted_profile=profile,
        validation_report=report,
        status="interpreted" if report.ready_for_optimization else "needs_review",
        llm_audit=_audit(result),
    )
    repository.save(document)
    return document


@router.patch("/{request_id}/confirm", response_model=DietRequestDocument)
def confirm_request(
    request_id: str,
    payload: ConfirmRequest,
    repository: RequestRepositoryDep,
    foods: FoodRepositoryDep,
) -> DietRequestDocument:
    document = repository.get(request_id)
    if document is None:
        raise HTTPException(status_code=404, detail=f"Solicitud no encontrada: {request_id}")
    if document.status == "confirmed":
        raise HTTPException(
            status_code=409,
            detail="la solicitud ya fue confirmada; el perfil interpretado es inmutable",
        )

    report = validate_profile(payload.profile, foods)
    updated = document.model_copy(
        update={
            "confirmed_profile": payload.profile,
            "reviewed_by": payload.reviewed_by,
            "confirmed_at": datetime.now(UTC),
            "status": "confirmed",
            "validation_report": report,
        }
    )
    updated = DietRequestDocument.model_validate(updated.model_dump())
    repository.save(updated)
    return updated


@router.get("/{request_id}", response_model=DietRequestDocument)
def get_request(
    request_id: str,
    repository: RequestRepositoryDep,
) -> DietRequestDocument:
    document = repository.get(request_id)
    if document is None:
        raise HTTPException(status_code=404, detail=f"Solicitud no encontrada: {request_id}")
    return document

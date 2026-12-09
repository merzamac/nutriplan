"""Endpoints del optimizador de planes semanales (Fase 3)."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query

from app.api.deps import (
    FoodRepositoryDep,
    OptimizerDep,
    PlanRepositoryDep,
    RequestRepositoryDep,
    VerifierDep,
)
from app.interpreter.validator import validate_profile
from app.optimizer.weekly import OptimizationError
from app.schemas.plan import GeneratePlanRequest, WeeklyPlan
from app.schemas.profile import REQUEST_ID_PATTERN
from app.schemas.verification import VerificationReport

router = APIRouter(prefix="/plans", tags=["planes"])


@router.post("", response_model=WeeklyPlan, status_code=201)
def generate_plan(
    payload: GeneratePlanRequest,
    optimizer: OptimizerDep,
    verifier: VerifierDep,
    plans: PlanRepositoryDep,
    requests: RequestRepositoryDep,
    foods: FoodRepositoryDep,
) -> WeeklyPlan:
    profile = payload.profile
    request_id = payload.request_id

    if request_id is not None:
        document = requests.get(request_id)
        if document is None:
            raise HTTPException(
                status_code=404, detail=f"Solicitud no encontrada: {request_id}"
            )
        if document.status != "confirmed" or document.confirmed_profile is None:
            raise HTTPException(
                status_code=409,
                detail=(
                    "la solicitud debe estar confirmada por un profesional antes "
                    "de generar el plan"
                ),
            )
        profile = document.confirmed_profile

    if profile is None:  # defensa; el esquema ya exige request_id o profile
        raise HTTPException(status_code=422, detail="falta el perfil a optimizar")
    if profile.targets.target_kcal is None:
        raise HTTPException(
            status_code=422,
            detail="el perfil no define target_kcal; no se puede optimizar",
        )

    report = validate_profile(profile, foods)
    try:
        plan = optimizer.generate(profile, request_id=request_id)
    except OptimizationError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error

    if report.warnings:
        merged = [*plan.warnings, *report.warnings]
        plan = plan.model_copy(update={"warnings": list(dict.fromkeys(merged))})

    verification = verifier.verify(plan)
    plan = plan.model_copy(update={"verification": verification})
    plans.save(plan)
    return plan


@router.post("/verify", response_model=VerificationReport)
def verify_external_plan(
    plan: WeeklyPlan,
    verifier: VerifierDep,
) -> VerificationReport:
    return verifier.verify(plan)


@router.get("", response_model=list[WeeklyPlan])
def list_plans(
    plans: PlanRepositoryDep,
    request_id: str | None = Query(default=None, pattern=REQUEST_ID_PATTERN),
    limit: int = Query(default=20, ge=1, le=100),
) -> list[WeeklyPlan]:
    return plans.list(request_id=request_id, limit=limit)


@router.get("/{plan_id}", response_model=WeeklyPlan)
def get_plan(plan_id: str, plans: PlanRepositoryDep) -> WeeklyPlan:
    plan = plans.get(plan_id)
    if plan is None:
        raise HTTPException(status_code=404, detail=f"Plan no encontrado: {plan_id}")
    return plan


@router.post("/{plan_id}/verify", response_model=VerificationReport)
def verify_stored_plan(
    plan_id: str,
    plans: PlanRepositoryDep,
    verifier: VerifierDep,
) -> VerificationReport:
    plan = plans.get(plan_id)
    if plan is None:
        raise HTTPException(status_code=404, detail=f"Plan no encontrado: {plan_id}")
    report = verifier.verify(plan)
    updated = plan.model_copy(update={"verification": report})
    plans.save(updated)
    return report


@router.get("/{plan_id}/verification", response_model=VerificationReport)
def get_plan_verification(
    plan_id: str,
    plans: PlanRepositoryDep,
) -> VerificationReport:
    plan = plans.get(plan_id)
    if plan is None:
        raise HTTPException(status_code=404, detail=f"Plan no encontrado: {plan_id}")
    if plan.verification is None:
        raise HTTPException(
            status_code=404,
            detail=f"El plan {plan_id} aun no ha sido verificado",
        )
    return plan.verification

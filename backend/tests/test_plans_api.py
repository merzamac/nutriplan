import secrets
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.api.deps import (
    get_plan_optimizer,
    get_plan_repository,
    get_request_repository,
)
from app.main import app
from app.repositories.plan_repository import JsonPlanRepository
from app.repositories.request_repository import JsonRequestRepository
from app.schemas.plan import (
    DAY_LABELS,
    SLOTS,
    DayPlan,
    MealPlan,
    NutritionTotals,
    PlanItem,
    SolverMetadata,
    WeeklyPlan,
)
from app.schemas.profile import (
    DietRequestDocument,
    GroundingReport,
    LLMAudit,
    LLMProfileDraft,
    NutritionProfile,
    ProfileValidationReport,
    RequestStatus,
)


def _sample_totals() -> NutritionTotals:
    return NutritionTotals(energy_kcal=500.0, protein_g=25.0, carbs_g=60.0, fat_g=18.0)


def _day_totals() -> NutritionTotals:
    return NutritionTotals(energy_kcal=2000.0, protein_g=100.0, carbs_g=240.0, fat_g=72.0)


def _weekly_totals() -> NutritionTotals:
    return NutritionTotals(
        energy_kcal=14000.0, protein_g=700.0, carbs_g=1680.0, fat_g=504.0
    )


def _build_template_plan(profile: NutritionProfile, request_id: str | None) -> WeeklyPlan:
    meal_totals = _sample_totals()
    days: list[DayPlan] = []
    for day_index in range(7):
        meals = [
            MealPlan(
                slot=slot,
                items=[
                    PlanItem(
                        food_id="arroz-blanco-cocido",
                        name="Arroz blanco cocido",
                        grams=150.0,
                        nutrition=meal_totals,
                    )
                ],
                totals=meal_totals,
            )
            for slot in SLOTS
        ]
        days.append(
            DayPlan(
                day_index=day_index,
                label=DAY_LABELS[day_index],
                meals=meals,
                totals=_day_totals(),
            )
        )
    return WeeklyPlan(
        id=f"plan_{secrets.token_hex(6)}",
        request_id=request_id,
        created_at=datetime.now(UTC),
        profile=profile,
        days=days,
        weekly_totals=_weekly_totals(),
        daily_average=_day_totals(),
        solver=SolverMetadata(
            status="optimal",
            solver_name="appsi_highs",
            termination_condition="optimal",
            objective_value=4200.0,
            solve_time_sec=0.25,
            time_limit_sec=30,
            has_solution=True,
        ),
        warnings=[],
    )


class FakeOptimizer:
    def generate(
        self, profile: NutritionProfile, *, request_id: str | None = None
    ) -> WeeklyPlan:
        return _build_template_plan(profile, request_id)


def _build_request_document(
    request_id: str,
    status: RequestStatus,
    profile: NutritionProfile,
) -> DietRequestDocument:
    now = datetime.now(UTC)
    return DietRequestDocument(
        id=request_id,
        created_at=now,
        raw_text="Necesito un plan de 2000 kcal para toda la semana",
        interpreted_profile=profile,
        validation_report=ProfileValidationReport(
            ready_for_optimization=profile.targets.target_kcal is not None,
            missing_fields=[],
            grounding=GroundingReport(),
        ),
        confirmed_profile=profile if status == "confirmed" else None,
        reviewed_by="nutricionista-demo" if status == "confirmed" else None,
        confirmed_at=now if status == "confirmed" else None,
        status=status,
        llm_audit=LLMAudit(
            provider="gemini",
            requested_model="gemini-2.5-flash",
            resolved_model="gemini-2.5-flash",
            prompt_version="1.0.0",
            temperature=0.0,
            structured_output_mode="json_schema",
            latency_ms=10,
            models_snapshot_hash="0" * 40,
            raw_response="{}",
        ),
    )


@pytest.fixture
def plan_repository(tmp_path: Path) -> JsonPlanRepository:
    return JsonPlanRepository(tmp_path / "plans")


@pytest.fixture
def request_repository(tmp_path: Path) -> JsonRequestRepository:
    return JsonRequestRepository(tmp_path / "requests")


@pytest.fixture
def client(
    plan_repository: JsonPlanRepository,
    request_repository: JsonRequestRepository,
) -> Iterator[TestClient]:
    app.dependency_overrides[get_plan_repository] = lambda: plan_repository
    app.dependency_overrides[get_request_repository] = lambda: request_repository
    app.dependency_overrides[get_plan_optimizer] = lambda: FakeOptimizer()
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def test_generar_plan_desde_solicitud_confirmada(
    client: TestClient,
    request_repository: JsonRequestRepository,
    plan_repository: JsonPlanRepository,
) -> None:
    profile = LLMProfileDraft(target_kcal=2000).to_profile()
    request_repository.save(_build_request_document("req_000000000001", "confirmed", profile))

    response = client.post("/api/v1/plans", json={"request_id": "req_000000000001"})
    assert response.status_code == 201
    body = response.json()
    assert body["request_id"] == "req_000000000001"
    assert body["solver"]["status"] == "optimal"
    assert len(body["days"]) == 7
    assert plan_repository.get(body["id"]) is not None


def test_generar_plan_desde_perfil_directo(client: TestClient) -> None:
    profile = LLMProfileDraft(target_kcal=2200, protein_g=120, carbs_g=270, fat_g=70).to_profile()
    response = client.post("/api/v1/plans", json={"profile": profile.model_dump()})
    assert response.status_code == 201
    body = response.json()
    assert body["request_id"] is None
    assert body["profile"]["targets"]["target_kcal"] == 2200


def test_solicitud_no_confirmada_devuelve_409(
    client: TestClient, request_repository: JsonRequestRepository
) -> None:
    profile = LLMProfileDraft(target_kcal=2000).to_profile()
    request_repository.save(_build_request_document("req_000000000002", "interpreted", profile))

    response = client.post("/api/v1/plans", json={"request_id": "req_000000000002"})
    assert response.status_code == 409


def test_solicitud_inexistente_devuelve_404(client: TestClient) -> None:
    response = client.post("/api/v1/plans", json={"request_id": "req_ffffffffffff"})
    assert response.status_code == 404


def test_perfil_sin_target_kcal_devuelve_422(client: TestClient) -> None:
    profile = LLMProfileDraft(protein_g=100).to_profile()
    response = client.post("/api/v1/plans", json={"profile": profile.model_dump()})
    assert response.status_code == 422


def test_request_id_y_profile_excluyentes_devuelve_422(client: TestClient) -> None:
    profile = LLMProfileDraft(target_kcal=2000).to_profile()
    assert client.post("/api/v1/plans", json={}).status_code == 422
    assert (
        client.post(
            "/api/v1/plans",
            json={"request_id": "req_000000000001", "profile": profile.model_dump()},
        ).status_code
        == 422
    )


def test_obtener_y_listar_planes(
    client: TestClient,
    request_repository: JsonRequestRepository,
    plan_repository: JsonPlanRepository,
) -> None:
    profile = LLMProfileDraft(target_kcal=2000).to_profile()
    request_repository.save(_build_request_document("req_000000000003", "confirmed", profile))
    first = _build_template_plan(profile, "req_000000000003").model_copy(
        update={
            "id": "plan_000000000001",
            "created_at": datetime.now(UTC) - timedelta(minutes=5),
        }
    )
    second = _build_template_plan(profile, None).model_copy(update={"id": "plan_000000000002"})
    plan_repository.save(first)
    plan_repository.save(second)

    detail = client.get("/api/v1/plans/plan_000000000001")
    assert detail.status_code == 200
    assert detail.json()["id"] == "plan_000000000001"
    assert client.get("/api/v1/plans/plan_ffffffffffff").status_code == 404

    listed = client.get("/api/v1/plans", params={"request_id": "req_000000000003"})
    assert listed.status_code == 200
    assert [item["id"] for item in listed.json()] == ["plan_000000000001"]

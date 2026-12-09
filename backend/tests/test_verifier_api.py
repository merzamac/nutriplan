from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.api.deps import (
    get_food_repository,
    get_plan_optimizer,
    get_plan_repository,
    get_plan_verifier,
    get_request_repository,
)
from app.core.config import settings
from app.main import app
from app.optimizer.weekly import WeeklyPlanOptimizer
from app.repositories.food_repository import JsonFoodRepository
from app.repositories.plan_repository import JsonPlanRepository
from app.repositories.request_repository import JsonRequestRepository
from app.schemas.plan import WeeklyPlan
from app.schemas.profile import LLMProfileDraft, NutritionConstraints, NutritionProfile
from app.verifier.audit import PlanVerifier


@pytest.fixture(scope="module")
def food_repository() -> JsonFoodRepository:
    return JsonFoodRepository(settings.catalog_path)


@pytest.fixture
def plan_repository(tmp_path: Path) -> JsonPlanRepository:
    return JsonPlanRepository(tmp_path / "plans")


@pytest.fixture
def request_repository(tmp_path: Path) -> JsonRequestRepository:
    return JsonRequestRepository(tmp_path / "requests")


@pytest.fixture
def client(
    food_repository: JsonFoodRepository,
    plan_repository: JsonPlanRepository,
    request_repository: JsonRequestRepository,
) -> Iterator[TestClient]:
    optimizer = WeeklyPlanOptimizer(
        food_repository,
        time_limit_sec=10,
        mip_gap=0.05,
        max_repetitions_per_food=7,
        min_items_per_meal=1,
        max_items_per_meal=4,
    )
    verifier = PlanVerifier(
        food_repository,
        max_repetitions_per_food=7,
        min_items_per_meal=1,
        max_items_per_meal=4,
    )
    app.dependency_overrides[get_food_repository] = lambda: food_repository
    app.dependency_overrides[get_plan_repository] = lambda: plan_repository
    app.dependency_overrides[get_request_repository] = lambda: request_repository
    app.dependency_overrides[get_plan_optimizer] = lambda: optimizer
    app.dependency_overrides[get_plan_verifier] = lambda: verifier
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def test_generar_plan_adjunta_verificacion_pass_y_la_persiste(
    client: TestClient, plan_repository: JsonPlanRepository
) -> None:
    profile = LLMProfileDraft(target_kcal=2000).to_profile()
    created = client.post("/api/v1/plans", json={"profile": profile.model_dump()})
    assert created.status_code == 201
    body = created.json()
    assert body["verification"] is not None
    assert body["verification"]["overall_status"] == "PASS"
    assert body["verification"]["outcome"] == "verified_pass"

    stored = plan_repository.get(body["id"])
    assert stored is not None
    assert stored.verification is not None
    assert stored.verification.overall_status == "PASS"

    fetched = client.get(f"/api/v1/plans/{body['id']}/verification")
    assert fetched.status_code == 200
    assert fetched.json()["overall_status"] == "PASS"


def test_verificar_plan_externo_detecta_alteracion_y_reverifica(
    client: TestClient, plan_repository: JsonPlanRepository
) -> None:
    profile = LLMProfileDraft(target_kcal=2000).to_profile()
    created = client.post("/api/v1/plans", json={"profile": profile.model_dump()}).json()
    plan = WeeklyPlan.model_validate(created)

    valid_resp = client.post("/api/v1/plans/verify", json=plan.model_dump(mode="json"))
    assert valid_resp.status_code == 200
    assert valid_resp.json()["overall_status"] == "PASS"

    # Inyectar incumplimiento: declarar excluido el primer alimento presente en el plan
    first_item = plan.days[0].meals[0].items[0]
    strict_profile = NutritionProfile(
        targets=plan.profile.targets,
        constraints=NutritionConstraints(excluded_foods=[first_item.name]),
        signals=plan.profile.signals,
    )
    tampered = plan.model_copy(update={"profile": strict_profile})

    fail_resp = client.post("/api/v1/plans/verify", json=tampered.model_dump(mode="json"))
    assert fail_resp.status_code == 200
    assert fail_resp.json()["overall_status"] == "FAIL"
    assert any(
        check["rule"] == "exclusions" and check["status"] == "FAIL"
        for check in fail_resp.json()["checks"]
    )

    plan_repository.save(tampered.model_copy(update={"verification": None}))
    assert client.get(f"/api/v1/plans/{tampered.id}/verification").status_code == 404

    reverified = client.post(f"/api/v1/plans/{tampered.id}/verify")
    assert reverified.status_code == 200
    assert reverified.json()["overall_status"] == "FAIL"
    assert client.get(f"/api/v1/plans/{tampered.id}/verification").status_code == 200


def test_verificacion_plan_inexistente_devuelve_404(client: TestClient) -> None:
    assert client.post("/api/v1/plans/plan_ffffffffffff/verify").status_code == 404
    assert client.get("/api/v1/plans/plan_ffffffffffff/verification").status_code == 404

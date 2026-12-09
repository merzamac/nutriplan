from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.api.deps import get_interpreter_factory, get_request_repository
from app.core.config import settings
from app.interpreter.base import Interpreter
from app.interpreter.factory import SettingsInterpreterFactory
from app.interpreter.mock import MockInterpreter
from app.main import app
from app.repositories.request_repository import JsonRequestRepository
from app.schemas.profile import LLMProfileDraft, Provider


class FakeFactory:
    def __init__(self, interpreter: Interpreter | None = None) -> None:
        self._interpreter = interpreter

    def create(self, provider: Provider, model: str | None = None) -> Interpreter:
        if self._interpreter is not None:
            return self._interpreter
        return MockInterpreter(provider=provider, model=model or "mock-model")


@pytest.fixture
def repository(tmp_path: Path) -> JsonRequestRepository:
    return JsonRequestRepository(tmp_path)


@pytest.fixture
def client(repository: JsonRequestRepository) -> Iterator[TestClient]:
    app.dependency_overrides[get_request_repository] = lambda: repository
    app.dependency_overrides[get_interpreter_factory] = lambda: FakeFactory()
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def test_listado_de_modelos_configurados() -> None:
    with TestClient(app) as test_client:
        response = test_client.get("/api/v1/requests/models")
    assert response.status_code == 200
    body = response.json()
    assert body["default_provider"] in {"gemini", "openrouter"}
    providers = {item["provider"]: item for item in body["providers"]}
    assert set(providers) == {"gemini", "openrouter"}
    for provider in providers.values():
        assert provider["models"]
        assert sum(1 for model in provider["models"] if model["default"]) == 1


def test_interpretar_guarda_solicitud(
    client: TestClient, repository: JsonRequestRepository
) -> None:
    response = client.post(
        "/api/v1/requests/interpret",
        json={"raw_text": "Necesito un plan de 2000 kcal para toda la semana"},
    )
    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "interpreted"
    assert body["interpreted_profile"]["targets"]["target_kcal"] == 2000
    assert body["llm_audit"]["provider"] == "gemini"
    assert body["llm_audit"]["requested_model"] == "mock-model"
    assert body["llm_audit"]["structured_output_mode"] == "json_schema"
    assert body["validation_report"]["ready_for_optimization"] is True
    stored = repository.get(body["id"])
    assert stored is not None
    assert stored.interpreted_profile.model_dump() == body["interpreted_profile"]


def test_texto_demasiado_corto_devuelve_422(client: TestClient) -> None:
    response = client.post("/api/v1/requests/interpret", json={"raw_text": "corto"})
    assert response.status_code == 422


def test_texto_demasiado_largo_devuelve_422(client: TestClient) -> None:
    response = client.post(
        "/api/v1/requests/interpret", json={"raw_text": "x" * 4001}
    )
    assert response.status_code == 422


def test_modelo_fuera_de_lista_devuelve_422(client: TestClient) -> None:
    app.dependency_overrides[get_interpreter_factory] = lambda: SettingsInterpreterFactory(
        settings
    )
    response = client.post(
        "/api/v1/requests/interpret",
        json={"raw_text": "Necesito un plan semanal", "model": "modelo-inventado"},
    )
    assert response.status_code == 422
    assert response.json()["detail"]["allowed_models"]


def test_confirmar_conserva_perfil_interpretado(client: TestClient) -> None:
    created = client.post(
        "/api/v1/requests/interpret",
        json={"raw_text": "Necesito un plan de 2000 kcal para toda la semana"},
    ).json()
    request_id = created["id"]

    confirmed = client.patch(
        f"/api/v1/requests/{request_id}/confirm",
        json={
            "profile": created["interpreted_profile"],
            "reviewed_by": "nutricionista-demo",
        },
    )
    assert confirmed.status_code == 200
    body = confirmed.json()
    assert body["status"] == "confirmed"
    assert body["reviewed_by"] == "nutricionista-demo"
    assert body["confirmed_at"] is not None
    assert body["interpreted_profile"] == created["interpreted_profile"]
    assert body["llm_audit"] == created["llm_audit"]

    again = client.patch(
        f"/api/v1/requests/{request_id}/confirm",
        json={
            "profile": created["interpreted_profile"],
            "reviewed_by": "nutricionista-demo",
        },
    )
    assert again.status_code == 409


def test_confirmar_perfil_invalido_devuelve_422(client: TestClient) -> None:
    created = client.post(
        "/api/v1/requests/interpret",
        json={"raw_text": "Necesito un plan de 2000 kcal para toda la semana"},
    ).json()
    profile = created["interpreted_profile"]
    profile["targets"]["target_kcal"] = 9000
    response = client.patch(
        f"/api/v1/requests/{created['id']}/confirm",
        json={"profile": profile, "reviewed_by": "nutricionista-demo"},
    )
    assert response.status_code == 422


def test_obtener_solicitud_inexistente_devuelve_404(client: TestClient) -> None:
    assert client.get("/api/v1/requests/req_ffffffffffff").status_code == 404


def test_perfil_fuera_de_rango_devuelve_422(client: TestClient) -> None:
    app.dependency_overrides[get_interpreter_factory] = lambda: FakeFactory(
        MockInterpreter(draft=LLMProfileDraft(target_kcal=9000))
    )
    response = client.post(
        "/api/v1/requests/interpret",
        json={"raw_text": "Necesito un plan de 9000 kcal al dia"},
    )
    assert response.status_code == 422
    assert "canonico" in response.json()["detail"]["message"]


def test_obtener_solicitud_despues_de_confirmar(client: TestClient) -> None:
    created = client.post(
        "/api/v1/requests/interpret",
        json={"raw_text": "Necesito un plan de 2000 kcal para toda la semana"},
    ).json()
    client.patch(
        f"/api/v1/requests/{created['id']}/confirm",
        json={
            "profile": created["interpreted_profile"],
            "reviewed_by": "nutricionista-demo",
        },
    )
    response = client.get(f"/api/v1/requests/{created['id']}")
    assert response.status_code == 200
    assert response.json()["status"] == "confirmed"

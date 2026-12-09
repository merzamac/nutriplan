from datetime import UTC, datetime
from pathlib import Path

import pytest

from app.core.config import settings
from app.interpreter.validator import validate_profile
from app.repositories.food_repository import JsonFoodRepository
from app.repositories.request_repository import JsonRequestRepository
from app.schemas.profile import (
    DietRequestDocument,
    LLMAudit,
    LLMProfileDraft,
    TokenUsage,
)


def build_document(request_id: str = "req_0123456789ab") -> DietRequestDocument:
    profile = LLMProfileDraft(
        target_kcal=2000, protein_g=100, carbs_g=250, fat_g=67
    ).to_profile()
    report = validate_profile(profile, JsonFoodRepository(settings.catalog_path))
    return DietRequestDocument(
        id=request_id,
        created_at=datetime.now(UTC),
        raw_text="Necesito un plan de 2000 kcal sin pollo",
        interpreted_profile=profile,
        validation_report=report,
        status="interpreted",
        llm_audit=LLMAudit(
            provider="gemini",
            requested_model="gemini-2.5-flash",
            resolved_model="gemini-2.5-flash",
            prompt_version="1.0.0",
            structured_output_mode="json_schema",
            latency_ms=12,
            token_usage=TokenUsage(prompt_tokens=10, completion_tokens=20, total_tokens=30),
            models_snapshot_hash="abc",
            raw_response="{}",
        ),
    )


def test_guardar_y_recuperar(tmp_path: Path) -> None:
    repository = JsonRequestRepository(tmp_path)
    document = build_document()
    repository.save(document)
    recovered = repository.get(document.id)
    assert recovered is not None
    assert recovered.interpreted_profile == document.interpreted_profile
    assert recovered.llm_audit == document.llm_audit


def test_listado_ordenado_por_fecha(tmp_path: Path) -> None:
    repository = JsonRequestRepository(tmp_path)
    first = build_document("req_000000000001")
    second = build_document("req_000000000002").model_copy(
        update={"created_at": datetime(2030, 1, 1, tzinfo=UTC)}
    )
    repository.save(first)
    repository.save(second)
    items = repository.list()
    assert [item.id for item in items] == [second.id, first.id]


def test_obtener_inexistente_devuelve_none(tmp_path: Path) -> None:
    repository = JsonRequestRepository(tmp_path)
    assert repository.get("req_ffffffffffff") is None


def test_id_invalido_no_escapa_del_directorio(tmp_path: Path) -> None:
    repository = JsonRequestRepository(tmp_path)
    assert repository.get("../secreto") is None
    bad = build_document().model_copy(update={"id": "../../secreto"})
    with pytest.raises(ValueError):
        repository.save(bad)

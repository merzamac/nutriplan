from __future__ import annotations

from copy import deepcopy
from datetime import UTC, datetime, timedelta
from typing import Any, cast

import pytest
from pymongo import DESCENDING
from pymongo.database import Database

from app.core.config import settings
from app.repositories.food_repository import JsonFoodRepository
from app.repositories.mongo_repository import (
    MongoFoodRepository,
    MongoPlanRepository,
    MongoRequestRepository,
)
from app.schemas.plan import NutritionTotals, SolverMetadata, WeeklyPlan
from app.schemas.profile import (
    DietRequestDocument,
    GroundingReport,
    LLMAudit,
    LLMProfileDraft,
    ProfileValidationReport,
)


class FakeCursor:
    def __init__(self, docs: list[dict[str, Any]]) -> None:
        self._docs = docs

    def sort(self, key: str, direction: int = 1) -> FakeCursor:
        reverse = direction == DESCENDING
        self._docs.sort(key=lambda item: item.get(key, ""), reverse=reverse)
        return self

    def limit(self, count: int) -> list[dict[str, Any]]:
        return [deepcopy(doc) for doc in self._docs[:count]]

    def __iter__(self) -> Any:
        return iter([deepcopy(doc) for doc in self._docs])


class FakeCollection:
    def __init__(self) -> None:
        self._store: dict[str, dict[str, Any]] = {}

    def replace_one(
        self, filt: dict[str, Any], payload: dict[str, Any], *, upsert: bool = False
    ) -> None:
        key = str(filt["_id"])
        if key in self._store or upsert:
            self._store[key] = deepcopy(payload)

    def find_one(self, filt: dict[str, Any]) -> dict[str, Any] | None:
        doc = self._store.get(str(filt["_id"]))
        return deepcopy(doc) if doc is not None else None

    def find(self, criteria: dict[str, Any]) -> FakeCursor:
        matched: list[dict[str, Any]] = []
        for doc in self._store.values():
            ok = True
            for key, expected in criteria.items():
                value = doc.get(key)
                if isinstance(value, list):
                    if expected not in value:
                        ok = False
                        break
                elif value != expected:
                    ok = False
                    break
            if ok:
                matched.append(doc)
        return FakeCursor(matched)

    def count_documents(self, criteria: dict[str, Any]) -> int:
        return len(list(self.find(criteria)))


class FakeDatabase:
    def __init__(self) -> None:
        self._collections: dict[str, FakeCollection] = {}

    def __getitem__(self, name: str) -> FakeCollection:
        if name not in self._collections:
            self._collections[name] = FakeCollection()
        return self._collections[name]


def _fake_db() -> Database[dict[str, Any]]:
    return cast(Database[dict[str, Any]], FakeDatabase())


def test_mongo_food_repository_seed_y_filtros() -> None:
    db = _fake_db()
    repo = MongoFoodRepository(db)
    items = JsonFoodRepository(settings.catalog_path).list(limit=25)
    assert repo.seed(items) == 25
    assert repo.count() == 25

    first = items[0]
    fetched = repo.get(first.id)
    assert fetched is not None
    assert fetched.name == first.name
    assert repo.get("no-existe") is None

    by_category = repo.list(category=first.category)
    assert any(food.id == first.id for food in by_category)
    searched = repo.list(query=first.name.split()[0])
    assert any(food.id == first.id for food in searched)


def test_mongo_request_repository_roundtrip_y_orden() -> None:
    db = _fake_db()
    repo = MongoRequestRepository(db)
    profile = LLMProfileDraft(target_kcal=2000).to_profile()
    now = datetime.now(UTC)
    doc1 = DietRequestDocument(
        id="req_000000000001",
        created_at=now - timedelta(minutes=5),
        raw_text="Plan de 2000 kcal para toda la semana",
        interpreted_profile=profile,
        validation_report=ProfileValidationReport(
            ready_for_optimization=True, grounding=GroundingReport()
        ),
        status="interpreted",
        llm_audit=LLMAudit(
            provider="gemini",
            requested_model="gemini-2.5-flash",
            prompt_version="1.0.0",
            structured_output_mode="json_schema",
            latency_ms=10,
            models_snapshot_hash="0" * 40,
            raw_response="{}",
        ),
    )
    doc2 = doc1.model_copy(update={"id": "req_000000000002", "created_at": now})
    repo.save(doc1)
    repo.save(doc2)

    assert repo.get("req_000000000001") is not None
    assert repo.get("invalido") is None
    assert [d.id for d in repo.list()] == ["req_000000000002", "req_000000000001"]

    with pytest.raises(ValueError):
        repo.save(doc1.model_copy(update={"id": "malo"}))


def test_mongo_plan_repository_roundtrip_y_filtro() -> None:
    db = _fake_db()
    repo = MongoPlanRepository(db)
    zero = NutritionTotals(energy_kcal=0, protein_g=0, carbs_g=0, fat_g=0)
    now = datetime.now(UTC)
    plan1 = WeeklyPlan(
        id="plan_000000000001",
        request_id="req_000000000001",
        created_at=now - timedelta(minutes=5),
        profile=LLMProfileDraft(target_kcal=2000).to_profile(),
        days=[],
        weekly_totals=zero,
        daily_average=zero,
        solver=SolverMetadata(
            status="infeasible",
            solver_name="appsi_highs",
            termination_condition="infeasible",
            solve_time_sec=0.1,
            time_limit_sec=10,
            has_solution=False,
        ),
    )
    plan2 = plan1.model_copy(
        update={
            "id": "plan_000000000002",
            "request_id": "req_000000000002",
            "created_at": now,
        }
    )
    repo.save(plan1)
    repo.save(plan2)

    assert repo.get("plan_000000000001") is not None
    assert repo.get("invalido") is None
    assert [p.id for p in repo.list()] == ["plan_000000000002", "plan_000000000001"]
    assert [p.id for p in repo.list(request_id="req_000000000001")] == [
        "plan_000000000001"
    ]

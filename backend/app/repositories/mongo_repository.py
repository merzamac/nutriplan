"""Repositorios respaldados por MongoDB para entorno Cloud-Native (AWS Lambda / Docker)."""

from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any

from pymongo import DESCENDING
from pymongo.database import Database

from app.repositories.food_repository import normalize
from app.schemas.food import FoodItem
from app.schemas.plan import PLAN_ID_PATTERN, WeeklyPlan
from app.schemas.profile import REQUEST_ID_PATTERN, DietRequestDocument

_REQ_ID = re.compile(REQUEST_ID_PATTERN)
_PLAN_ID = re.compile(PLAN_ID_PATTERN)


def _strip_mongo_id(document: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in document.items() if key != "_id"}


class MongoFoodRepository:
    """Repositorio de alimentos respaldado por la coleccion `foods` en MongoDB."""

    def __init__(self, database: Database[dict[str, Any]]) -> None:
        self._collection = database["foods"]

    def seed(self, items: Iterable[FoodItem]) -> int:
        count = 0
        for item in items:
            payload = item.model_dump(mode="json")
            payload["_id"] = item.id
            self._collection.replace_one({"_id": item.id}, payload, upsert=True)
            count += 1
        return count

    def list(
        self,
        *,
        category: str | None = None,
        meal_slot: str | None = None,
        tag: str | None = None,
        query: str | None = None,
        offset: int = 0,
        limit: int | None = None,
    ) -> list[FoodItem]:
        criteria: dict[str, Any] = {}
        if category:
            criteria["category"] = category
        if meal_slot:
            criteria["meal_slots"] = meal_slot

        items = [
            FoodItem.model_validate(_strip_mongo_id(doc))
            for doc in self._collection.find(criteria).sort("name", 1)
        ]

        if tag:
            normalized_tag = normalize(tag)
            items = [
                item for item in items if normalized_tag in map(normalize, item.tags)
            ]
        if query:
            needle = normalize(query)
            items = [
                item
                for item in items
                if needle in normalize(item.name)
                or any(needle in normalize(item_tag) for item_tag in item.tags)
            ]

        start = max(offset, 0)
        if limit is None:
            return items[start:]
        return items[start : start + max(limit, 0)]

    def get(self, food_id: str) -> FoodItem | None:
        doc = self._collection.find_one({"_id": food_id})
        if doc is None:
            return None
        return FoodItem.model_validate(_strip_mongo_id(doc))

    def count(self) -> int:
        return int(self._collection.count_documents({}))


class MongoRequestRepository:
    """Repositorio de solicitudes respaldado por la coleccion `requests` en MongoDB."""

    def __init__(self, database: Database[dict[str, Any]]) -> None:
        self._collection = database["requests"]

    def save(self, document: DietRequestDocument) -> None:
        if not _REQ_ID.fullmatch(document.id):
            raise ValueError(f"id de solicitud invalido: {document.id!r}")
        payload = document.model_dump(mode="json")
        payload["_id"] = document.id
        self._collection.replace_one({"_id": document.id}, payload, upsert=True)

    def get(self, request_id: str) -> DietRequestDocument | None:
        if not _REQ_ID.fullmatch(request_id):
            return None
        doc = self._collection.find_one({"_id": request_id})
        if doc is None:
            return None
        return DietRequestDocument.model_validate(_strip_mongo_id(doc))

    def list(self, *, limit: int = 100) -> list[DietRequestDocument]:
        cursor = self._collection.find({}).sort("created_at", DESCENDING).limit(limit)
        return [DietRequestDocument.model_validate(_strip_mongo_id(doc)) for doc in cursor]


class MongoPlanRepository:
    """Repositorio de planes semanales respaldado por la coleccion `plans` en MongoDB."""

    def __init__(self, database: Database[dict[str, Any]]) -> None:
        self._collection = database["plans"]

    def save(self, plan: WeeklyPlan) -> None:
        if not _PLAN_ID.fullmatch(plan.id):
            raise ValueError(f"id de plan invalido: {plan.id!r}")
        payload = plan.model_dump(mode="json")
        payload["_id"] = plan.id
        self._collection.replace_one({"_id": plan.id}, payload, upsert=True)

    def get(self, plan_id: str) -> WeeklyPlan | None:
        if not _PLAN_ID.fullmatch(plan_id):
            return None
        doc = self._collection.find_one({"_id": plan_id})
        if doc is None:
            return None
        return WeeklyPlan.model_validate(_strip_mongo_id(doc))

    def list(
        self, *, request_id: str | None = None, limit: int = 100
    ) -> list[WeeklyPlan]:
        criteria: dict[str, Any] = {}
        if request_id is not None:
            criteria["request_id"] = request_id
        cursor = (
            self._collection.find(criteria).sort("created_at", DESCENDING).limit(limit)
        )
        return [WeeklyPlan.model_validate(_strip_mongo_id(doc)) for doc in cursor]

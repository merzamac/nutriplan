"""Acceso al catalogo de alimentos.

La interfaz `FoodRepository` permite intercambiar la fuente de datos sin tocar
la API: hoy JSON local (Fase 1) y mas adelante MongoDB (Fase 0.5).
"""

from __future__ import annotations

import re
import unicodedata
from pathlib import Path
from typing import Protocol

from app.schemas.food import FoodCatalog, FoodItem


def normalize(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(char for char in decomposed if not unicodedata.combining(char)).lower()


def matches_term(term: str, name: str) -> bool:
    """Coincidencia por palabra completa, ignorando tildes y mayusculas.

    Evita que un termino como "pollo" active "repollo".
    """
    needle = normalize(term).strip()
    if not needle:
        return False
    haystack = normalize(name)
    pattern = r"(?<![a-z0-9])" + re.escape(needle) + r"(?![a-z0-9])"
    return re.search(pattern, haystack) is not None


class FoodRepository(Protocol):
    def list(
        self,
        *,
        category: str | None = None,
        meal_slot: str | None = None,
        tag: str | None = None,
        query: str | None = None,
        offset: int = 0,
        limit: int | None = None,
    ) -> list[FoodItem]: ...

    def get(self, food_id: str) -> FoodItem | None: ...

    def count(self) -> int: ...


class JsonFoodRepository:
    """Repositorio de solo lectura respaldado por data/catalog.json."""

    def __init__(self, path: Path) -> None:
        self._path = Path(path)
        self._catalog: FoodCatalog | None = None

    @property
    def catalog(self) -> FoodCatalog:
        if self._catalog is None:
            payload = self._path.read_text(encoding="utf-8")
            self._catalog = FoodCatalog.model_validate_json(payload)
        return self._catalog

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
        items = self.catalog.items

        if category:
            items = [item for item in items if item.category == category]
        if meal_slot:
            items = [item for item in items if meal_slot in item.meal_slots]
        if tag:
            normalized_tag = normalize(tag)
            items = [item for item in items if normalized_tag in map(normalize, item.tags)]
        if query:
            needle = normalize(query)
            items = [
                item
                for item in items
                if needle in normalize(item.name)
                or any(needle in normalize(tag) for tag in item.tags)
            ]

        start = max(offset, 0)
        if limit is None:
            return items[start:]
        return items[start : start + max(limit, 0)]

    def get(self, food_id: str) -> FoodItem | None:
        return next((item for item in self.catalog.items if item.id == food_id), None)

    def count(self) -> int:
        return len(self.catalog.items)

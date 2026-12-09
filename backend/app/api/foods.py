from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query

from app.core.config import settings
from app.repositories.food_repository import FoodRepository, JsonFoodRepository
from app.schemas.food import FoodCategory, FoodItem, MealSlot

router = APIRouter(prefix="/foods", tags=["catalogo"])

_repository: FoodRepository | None = None


def get_repository() -> FoodRepository:
    global _repository
    if _repository is None:
        _repository = JsonFoodRepository(settings.catalog_path)
    return _repository


@router.get("/search", response_model=list[FoodItem])
def search_foods(
    q: str = Query(min_length=2, description="Texto a buscar en nombre o etiquetas"),
    limit: int = Query(default=20, ge=1, le=100),
) -> list[FoodItem]:
    return get_repository().list(query=q, limit=limit)


@router.get("", response_model=list[FoodItem])
def list_foods(
    category: FoodCategory | None = None,
    meal_slot: MealSlot | None = None,
    tag: str | None = None,
    q: str | None = Query(default=None, description="Texto a buscar en nombre o etiquetas"),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
) -> list[FoodItem]:
    return get_repository().list(
        category=category,
        meal_slot=meal_slot,
        tag=tag,
        query=q,
        offset=offset,
        limit=limit,
    )


@router.get("/{food_id}", response_model=FoodItem)
def get_food(food_id: str) -> FoodItem:
    food = get_repository().get(food_id)
    if food is None:
        raise HTTPException(status_code=404, detail=f"Alimento no encontrado: {food_id}")
    return food

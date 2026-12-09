"""Contratos del catalogo de alimentos.

Los valores nutricionales se expresan por 100 g de parte comestible en el
estado de preparacion declarado, tal como los publica la Tabla de Composicion
de Alimentos del INN (revision 2012).
"""

from __future__ import annotations

import re
import unicodedata
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

FoodCategory = Literal[
    "cereal",
    "tuberculo",
    "leguminosa",
    "carne",
    "pescado",
    "huevo",
    "lacteo",
    "vegetal",
    "fruta",
    "grasa",
    "fruto_seco",
    "preparacion",
]

PreparationState = Literal["crudo", "cocido", "enlatado", "procesado"]

MealSlot = Literal["desayuno", "almuerzo", "cena", "merienda"]

CATEGORIES: tuple[str, ...] = (
    "cereal",
    "tuberculo",
    "leguminosa",
    "carne",
    "pescado",
    "huevo",
    "lacteo",
    "vegetal",
    "fruta",
    "grasa",
    "fruto_seco",
    "preparacion",
)

ID_PATTERN = r"^[a-z0-9]+(?:-[a-z0-9]+)*$"


def slugify(text: str) -> str:
    """Convierte un nombre en un identificador estable (sin tildes ni simbolos)."""
    normalized = unicodedata.normalize("NFKD", text)
    ascii_text = "".join(char for char in normalized if not unicodedata.combining(char))
    ascii_text = ascii_text.lower().replace("&", " y ")
    return re.sub(r"[^a-z0-9]+", "-", ascii_text).strip("-")


class NutritionPer100g(BaseModel):
    model_config = ConfigDict(extra="forbid")

    energy_kcal: float = Field(ge=0, le=900)
    protein_g: float = Field(ge=0, le=100)
    fat_g: float = Field(ge=0, le=100)
    carbs_g: float = Field(ge=0, le=100)
    fiber_g: float | None = Field(default=None, ge=0, le=100)


class PortionBounds(BaseModel):
    model_config = ConfigDict(extra="forbid")

    min_g: float = Field(gt=0, le=1000)
    max_g: float = Field(gt=0, le=1000)

    @model_validator(mode="after")
    def check_order(self) -> PortionBounds:
        if self.max_g < self.min_g:
            raise ValueError("max_g debe ser mayor o igual que min_g")
        return self


class FoodSource(BaseModel):
    model_config = ConfigDict(extra="forbid")

    institution: str = "Instituto Nacional de Nutricion (INN)"
    table: str = "Tabla de Composicion de Alimentos"
    edition: str = "Revision 2012"
    code: int = Field(gt=0)
    page: int = Field(gt=0)


class FoodItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=ID_PATTERN)
    name: str = Field(min_length=2, max_length=80)
    category: FoodCategory
    preparation_state: PreparationState
    meal_slots: list[MealSlot] = Field(min_length=1)
    nutrition_per_100g: NutritionPer100g
    portion_bounds_g: PortionBounds
    edible_fraction: float = Field(default=1.0, gt=0, le=1)
    household_measure: str = Field(min_length=2, max_length=80)
    yield_factor: float = Field(default=1.0, gt=0, le=5)
    tags: list[str] = Field(default_factory=list)
    source: FoodSource

    @model_validator(mode="after")
    def check_meal_slots_unique(self) -> FoodItem:
        if len(set(self.meal_slots)) != len(self.meal_slots):
            raise ValueError("meal_slots tiene valores repetidos")
        return self


class FoodCatalog(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: str
    description: str
    items: list[FoodItem] = Field(min_length=1)

    @model_validator(mode="after")
    def check_catalog(self) -> FoodCatalog:
        ids = [item.id for item in self.items]
        if len(set(ids)) != len(ids):
            duplicated = sorted({value for value in ids if ids.count(value) > 1})
            raise ValueError(f"ids duplicados: {duplicated}")
        missing = sorted(set(CATEGORIES) - {item.category for item in self.items})
        if missing:
            raise ValueError(f"categorias sin alimentos: {missing}")
        return self

    def by_category(self) -> dict[str, list[FoodItem]]:
        grouped: dict[str, list[FoodItem]] = {category: [] for category in CATEGORIES}
        for item in self.items:
            grouped[item.category].append(item)
        return grouped


def energy_estimate_kcal(nutrition: NutritionPer100g) -> float:
    """Energia estimada con factores de Atwater (4/4/9)."""
    return 4 * nutrition.protein_g + 4 * nutrition.carbs_g + 9 * nutrition.fat_g


def energy_deviation(nutrition: NutritionPer100g) -> float:
    """Desviacion relativa entre la energia declarada y la estimada."""
    if nutrition.energy_kcal == 0:
        return 0.0
    return abs(energy_estimate_kcal(nutrition) - nutrition.energy_kcal) / nutrition.energy_kcal

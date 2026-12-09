"""Valida data/catalog.json: esquema Pydantic, cobertura y coherencia energetica.

Salida distinta de cero solo si hay errores duros. Las desviaciones entre la
energia declarada y la estimada (Atwater 4/4/9) se reportan como advertencias,
segun la regla del plan de desarrollo: no rechazan el alimento.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "backend"))

from pydantic import ValidationError  # noqa: E402

from app.schemas.food import (  # noqa: E402
    CATEGORIES,
    FoodCatalog,
    energy_deviation,
)

CARALOG_PATH = PROJECT_ROOT / "data" / "catalog.json"

MIN_ITEMS = 150
MIN_PER_CATEGORY = 3
MAX_ENERGY_WARNINGS = 3
ENERGY_TOLERANCE = 0.20


def validate(path: Path) -> int:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        print(f"No existe el catalogo: {path}", file=sys.stderr)
        return 1
    except json.JSONDecodeError as error:
        print(f"JSON invalido: {error}", file=sys.stderr)
        return 1

    try:
        catalog = FoodCatalog.model_validate(payload)
    except ValidationError as error:
        print("El catalogo no cumple el esquema:", file=sys.stderr)
        for detail in error.errors():
            location = ".".join(str(part) for part in detail["loc"])
            print(f"  - {location}: {detail['msg']}", file=sys.stderr)
        return 1

    errors: list[str] = []
    warnings: list[str] = []

    if len(catalog.items) < MIN_ITEMS:
        errors.append(f"el catalogo tiene {len(catalog.items)} alimentos (minimo {MIN_ITEMS})")

    grouped = catalog.by_category()
    for category in CATEGORIES:
        count = len(grouped[category])
        if count < MIN_PER_CATEGORY:
            errors.append(f"categoria {category} con {count} alimentos (minimo {MIN_PER_CATEGORY})")

    codes = [food.source.code for food in catalog.items]
    if len(set(codes)) != len(codes):
        errors.append("hay codigos INN repetidos en el catalogo")

    names = [food.name.strip().lower() for food in catalog.items]
    if len(set(names)) != len(names):
        warnings.append("hay nombres repetidos")

    energy_warnings: list[str] = []
    for food in catalog.items:
        deviation = energy_deviation(food.nutrition_per_100g)
        if deviation > ENERGY_TOLERANCE:
            energy_warnings.append(
                f"{food.id}: {food.nutrition_per_100g.energy_kcal:.0f} kcal declaradas, "
                f"desviacion {deviation:.0%}"
            )
        if food.portion_bounds_g.max_g > 500 and food.category != "preparacion":
            warnings.append(f"{food.id}: porcion maxima de {food.portion_bounds_g.max_g:.0f} g")
        if not food.tags:
            warnings.append(f"{food.id}: sin etiquetas")

    if len(energy_warnings) > MAX_ENERGY_WARNINGS:
        errors.append(
            f"{len(energy_warnings)} alimentos con desviacion energetica >20% "
            f"(maximo permitido {MAX_ENERGY_WARNINGS})"
        )

    print(f"Catalogo: {path}")
    print(f"  version: {catalog.version}")
    print(f"  alimentos: {len(catalog.items)}")
    for category in CATEGORIES:
        print(f"    {category:12} {len(grouped[category]):>3}")

    if energy_warnings:
        print("  Advertencias de energia:")
        for warning in energy_warnings:
            print(f"    - {warning}")

    if warnings:
        print("  Advertencias:")
        for warning in warnings:
            print(f"    - {warning}")

    if errors:
        print("  ERRORES:")
        for error in errors:
            print(f"    - {error}")
        return 1

    print("  OK: catalogo valido")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--path", type=Path, default=CARALOG_PATH)
    args = parser.parse_args(argv)
    return validate(args.path)


if __name__ == "__main__":
    raise SystemExit(main())

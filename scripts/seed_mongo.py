"""Carga o actualiza el catalogo validado en la coleccion `foods` de MongoDB."""

from __future__ import annotations

import sys
from pathlib import Path

from pymongo import MongoClient

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.core.config import settings  # noqa: E402
from app.repositories.food_repository import JsonFoodRepository  # noqa: E402
from app.repositories.mongo_repository import MongoFoodRepository  # noqa: E402


def main() -> None:
    items = JsonFoodRepository(settings.catalog_path).list(limit=None)
    client: MongoClient[dict[str, object]] = MongoClient(
        settings.mongo_uri, serverSelectionTimeoutMS=5000
    )
    try:
        repo = MongoFoodRepository(client[settings.mongo_db_name])
        inserted = repo.seed(items)
        print(f"Seed completado: {inserted} alimentos en {settings.mongo_db_name}.foods")
    finally:
        client.close()


if __name__ == "__main__":
    main()

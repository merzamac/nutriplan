from app.core.config import settings
from app.repositories.food_repository import JsonFoodRepository


def test_repositorio_carga_catalogo() -> None:
    repository = JsonFoodRepository(settings.catalog_path)
    assert repository.count() == 150


def test_get_por_id() -> None:
    repository = JsonFoodRepository(settings.catalog_path)
    food = repository.get("lentejas-cocidas")
    assert food is not None
    assert food.category == "leguminosa"


def test_busqueda_sin_tildes() -> None:
    repository = JsonFoodRepository(settings.catalog_path)
    results = repository.list(query="pina")
    assert any(food.id == "pina" for food in results)


def test_filtro_por_etiqueta() -> None:
    repository = JsonFoodRepository(settings.catalog_path)
    results = repository.list(category="vegetal", tag="vegano")
    assert results
    assert all(food.category == "vegetal" for food in results)

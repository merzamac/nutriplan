from app.core.config import settings
from app.schemas.food import CATEGORIES, FoodCatalog, energy_deviation


def load_catalog() -> FoodCatalog:
    return FoodCatalog.model_validate_json(settings.catalog_path.read_text(encoding="utf-8"))


def test_catalogo_tiene_al_menos_150_alimentos() -> None:
    assert len(load_catalog().items) == 150


def test_todas_las_categorias_tienen_alimentos() -> None:
    grouped = load_catalog().by_category()
    assert set(grouped) == set(CATEGORIES)
    assert all(len(items) >= 3 for items in grouped.values())


def test_identificadores_unicos() -> None:
    items = load_catalog().items
    assert len({item.id for item in items}) == len(items)


def test_codigos_inn_unicos() -> None:
    items = load_catalog().items
    assert len({item.source.code for item in items}) == len(items)


def test_energia_declarada_coherente_con_macros() -> None:
    desviados = [
        item.id for item in load_catalog().items if energy_deviation(item.nutrition_per_100g) > 0.20
    ]
    assert len(desviados) <= 3


def test_porciones_coherentes() -> None:
    for item in load_catalog().items:
        assert item.portion_bounds_g.min_g < item.portion_bounds_g.max_g
        assert 0 < item.edible_fraction <= 1
        assert item.yield_factor > 0

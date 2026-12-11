from fastapi.testclient import TestClient

from app.api.deps import get_food_repository
from app.main import app
from app.schemas.food import FoodItem

client = TestClient(app)


class _StubRepository:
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
        return []

    def get(self, food_id: str) -> FoodItem | None:
        return None

    def count(self) -> int:
        return 0


def test_endpoints_usan_el_repositorio_compartido() -> None:
    app.dependency_overrides[get_food_repository] = _StubRepository
    try:
        assert client.get("/api/v1/foods").json() == []
        assert client.get("/api/v1/foods/no-existe").status_code == 404
    finally:
        app.dependency_overrides.pop(get_food_repository, None)



def test_listado_por_defecto_devuelve_50() -> None:
    response = client.get("/api/v1/foods")
    assert response.status_code == 200
    assert len(response.json()) == 50


def test_filtro_por_categoria() -> None:
    response = client.get("/api/v1/foods", params={"category": "carne", "limit": 200})
    foods = response.json()
    assert foods
    assert all(food["category"] == "carne" for food in foods)


def test_filtro_por_momento_del_dia() -> None:
    response = client.get("/api/v1/foods", params={"meal_slot": "merienda", "limit": 200})
    foods = response.json()
    assert foods
    assert all("merienda" in food["meal_slots"] for food in foods)


def test_busqueda_ignora_tildes() -> None:
    response = client.get("/api/v1/foods/search", params={"q": "platano"})
    assert response.status_code == 200
    assert any(food["id"] == "platano-maduro" for food in response.json())


def test_detalle_de_alimento() -> None:
    response = client.get("/api/v1/foods/arroz-blanco-cocido")
    assert response.status_code == 200
    food = response.json()
    assert food["name"] == "Arroz blanco cocido"
    assert food["nutrition_per_100g"]["energy_kcal"] == 106.0


def test_detalle_inexistente_devuelve_404() -> None:
    response = client.get("/api/v1/foods/no-existe")
    assert response.status_code == 404


def test_paginacion() -> None:
    primera = client.get("/api/v1/foods", params={"limit": 5, "offset": 0}).json()
    segunda = client.get("/api/v1/foods", params={"limit": 5, "offset": 5}).json()
    assert len(primera) == len(segunda) == 5
    assert {food["id"] for food in primera}.isdisjoint({food["id"] for food in segunda})


def test_categoria_invalida_devuelve_422() -> None:
    response = client.get("/api/v1/foods", params={"category": "dulces"})
    assert response.status_code == 422

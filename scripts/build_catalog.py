"""Genera data/catalog.json a partir de la extraccion cruda de la TCA 2012.

La lista curada fija que alimentos entran al catalogo (150), con nombre legible,
categoria propia, estado de preparacion, porciones y metadatos de porcion
comestible/rendimiento. Los valores nutricionales NO se escriben a mano: se
toman de data/raw/tca2012_extracted.csv por numero de alimento del INN.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from dataclasses import dataclass
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "backend"))

from app.schemas.food import (  # noqa: E402
    FoodCatalog,
    FoodItem,
    FoodSource,
    NutritionPer100g,
    PortionBounds,
    energy_deviation,
    slugify,
)

RAW_PATH = PROJECT_ROOT / "data" / "raw" / "tca2012_extracted.csv"
OUT_PATH = PROJECT_ROOT / "data" / "catalog.json"


@dataclass(frozen=True)
class Curated:
    code: int
    name: str
    category: str
    state: str = "cocido"
    portion: tuple[float, float] | None = None
    measure: str | None = None
    edible: float | None = None
    yield_factor: float | None = None
    tags: tuple[str, ...] = ()


def it(
    code: int,
    name: str,
    category: str,
    state: str = "cocido",
    portion: tuple[float, float] | None = None,
    measure: str | None = None,
    edible: float | None = None,
    yield_factor: float | None = None,
    tags: tuple[str, ...] = (),
) -> Curated:
    return Curated(
        code=code,
        name=name,
        category=category,
        state=state,
        portion=portion,
        measure=measure,
        edible=edible,
        yield_factor=yield_factor,
        tags=tags,
    )


DEFAULTS: dict[str, dict[str, object]] = {
    "cereal": {
        "slots": ("desayuno", "almuerzo", "cena"),
        "portion": (80, 300),
        "measure": "1 taza ≈ 200 g",
        "edible": 1.0,
        "yield": 1.0,
    },
    "tuberculo": {
        "slots": ("almuerzo", "cena"),
        "portion": (80, 300),
        "measure": "1 unidad mediana ≈ 150 g",
        "edible": 0.9,
        "yield": 1.0,
    },
    "leguminosa": {
        "slots": ("almuerzo", "cena"),
        "portion": (80, 250),
        "measure": "1 taza cocida ≈ 180 g",
        "edible": 1.0,
        "yield": 1.0,
    },
    "carne": {
        "slots": ("almuerzo", "cena"),
        "portion": (80, 250),
        "measure": "1 filete ≈ 120 g",
        "edible": 1.0,
        "yield": 0.75,
    },
    "pescado": {
        "slots": ("almuerzo", "cena"),
        "portion": (80, 250),
        "measure": "1 filete ≈ 130 g",
        "edible": 0.8,
        "yield": 0.8,
    },
    "huevo": {
        "slots": ("desayuno", "almuerzo", "cena"),
        "portion": (50, 150),
        "measure": "1 unidad ≈ 50 g",
        "edible": 0.88,
        "yield": 1.0,
    },
    "lacteo": {
        "slots": ("desayuno", "merienda"),
        "portion": (100, 300),
        "measure": "1 vaso ≈ 240 ml",
        "edible": 1.0,
        "yield": 1.0,
    },
    "vegetal": {
        "slots": ("almuerzo", "cena"),
        "portion": (50, 250),
        "measure": "1 taza ≈ 100 g",
        "edible": 0.9,
        "yield": 1.0,
    },
    "fruta": {
        "slots": ("desayuno", "merienda"),
        "portion": (80, 300),
        "measure": "1 unidad mediana ≈ 150 g",
        "edible": 0.8,
        "yield": 1.0,
    },
    "grasa": {
        "slots": ("desayuno", "almuerzo", "cena"),
        "portion": (5, 30),
        "measure": "1 cucharada ≈ 14 g",
        "edible": 1.0,
        "yield": 1.0,
    },
    "fruto_seco": {
        "slots": ("merienda",),
        "portion": (10, 50),
        "measure": "1 puñado ≈ 30 g",
        "edible": 1.0,
        "yield": 1.0,
    },
    "preparacion": {
        "slots": ("desayuno", "almuerzo", "cena"),
        "portion": (100, 400),
        "measure": "1 porción ≈ 200 g",
        "edible": 1.0,
        "yield": 1.0,
    },
}

VEGAN_CATEGORIES = {"tuberculo", "leguminosa", "vegetal", "fruta", "fruto_seco"}
VEGETARIAN_CATEGORIES = {"huevo", "lacteo"}
NON_VEGAN_CODES = {58, 549, 551}

ITEMS: list[Curated] = [
    # --- Cereales y derivados (20) ---
    it(2, "Arroz blanco cocido", "cereal", measure="1 taza cocida ≈ 200 g", tags=("sin-gluten",)),
    it(9, "Arroz integral cocido", "cereal", measure="1 taza cocida ≈ 200 g", tags=("sin-gluten",)),
    it(55, "Pasta cocida", "cereal", measure="1 taza cocida ≈ 200 g"),
    it(54, "Pasta cruda", "cereal", state="crudo", portion=(40, 120), measure="1 taza cruda ≈ 100 g", yield_factor=2.2),
    it(47, "Pan blanco de sandwich", "cereal", state="procesado", portion=(30, 150), measure="2 rebanadas ≈ 60 g"),
    it(51, "Pan integral de trigo", "cereal", state="procesado", portion=(30, 150), measure="2 rebanadas ≈ 60 g"),
    it(48, "Pan canilla", "cereal", state="procesado", portion=(30, 150), measure="1 unidad ≈ 80 g"),
    it(19, "Arepa de maíz amarillo", "cereal", portion=(60, 240), measure="1 arepa ≈ 120 g", tags=("sin-gluten",)),
    it(29, "Arepa de maíz blanco", "cereal", portion=(60, 240), measure="1 arepa ≈ 120 g", tags=("sin-gluten",)),
    it(22, "Harina de maíz precocida amarilla", "cereal", state="procesado", portion=(20, 100), measure="1 taza ≈ 120 g", tags=("sin-gluten",)),
    it(33, "Harina de maíz precocida blanca", "cereal", state="procesado", portion=(20, 100), measure="1 taza ≈ 120 g", tags=("sin-gluten",)),
    it(14, "Avena en hojuelas", "cereal", state="crudo", portion=(30, 120), measure="1/2 taza ≈ 40 g"),
    it(13, "Harina de avena", "cereal", state="procesado", portion=(20, 100), measure="1/4 taza ≈ 30 g"),
    it(16, "Cebada en grano", "cereal", state="crudo", portion=(30, 120), measure="1/2 taza ≈ 90 g"),
    it(18, "Cebada perlada", "cereal", state="crudo", portion=(30, 120), measure="1/2 taza ≈ 90 g"),
    it(31, "Maíz blanco en grano", "cereal", state="crudo", portion=(30, 150), measure="1/2 taza ≈ 80 g"),
    it(40, "Maíz tierno (jojoto)", "cereal", state="crudo", portion=(50, 200), measure="1 mazorca ≈ 150 g", tags=("sin-gluten",)),
    it(41, "Galletas de soda", "cereal", state="procesado", portion=(15, 60), measure="4 galletas ≈ 28 g"),
    it(45, "Galletas saltinas", "cereal", state="procesado", portion=(15, 60), measure="4 galletas ≈ 28 g"),
    it(58, "Pasta al huevo", "cereal", state="crudo", portion=(40, 120), measure="1 taza cruda ≈ 100 g", yield_factor=2.2),
    # --- Tuberculos y raices (8) ---
    it(348, "Papa", "tuberculo", state="crudo", measure="1 unidad mediana ≈ 150 g"),
    it(349, "Papa cocida", "tuberculo", measure="1 unidad mediana ≈ 150 g"),
    it(351, "Yuca", "tuberculo", state="crudo", measure="1 trozo ≈ 150 g"),
    it(352, "Yuca cocida", "tuberculo", measure="1 trozo ≈ 150 g"),
    it(343, "Ñame", "tuberculo", state="crudo"),
    it(344, "Ñame cocido", "tuberculo"),
    it(339, "Batata", "tuberculo", state="crudo"),
    it(337, "Apio (arracacha)", "tuberculo", state="crudo", tags=("sin-gluten",)),
    # --- Leguminosas (8) ---
    it(314, "Caraotas negras cocidas", "leguminosa"),
    it(317, "Caraotas rojas cocidas", "leguminosa"),
    it(311, "Caraotas blancas cocidas", "leguminosa"),
    it(330, "Lentejas cocidas", "leguminosa"),
    it(324, "Garbanzos cocidos", "leguminosa"),
    it(307, "Arvejas cocidas", "leguminosa"),
    it(332, "Quinchoncho cocido", "leguminosa"),
    it(334, "Soya en grano", "leguminosa", state="crudo", portion=(30, 120), measure="1/2 taza ≈ 90 g"),
    # --- Carnes (18) ---
    it(96, "Pechuga de pollo cocida", "carne", portion=(80, 220), measure="1 pechuga ≈ 150 g"),
    it(100, "Pechuga de pollo sin piel", "carne", state="crudo", portion=(80, 220), measure="1 pechuga ≈ 180 g"),
    it(94, "Muslo de pollo sin piel", "carne", state="crudo", measure="1 muslo ≈ 120 g"),
    it(102, "Pierna de pollo sin piel", "carne", state="crudo", measure="1 pierna ≈ 150 g"),
    it(110, "Lomo de cerdo magro", "carne", state="crudo"),
    it(107, "Chuleta de cerdo magra", "carne", state="crudo", measure="1 chuleta ≈ 130 g"),
    it(114, "Pernil de cerdo magro", "carne", state="crudo"),
    it(155, "Chocozuela de res", "carne", state="crudo"),
    it(156, "Falda de res", "carne", state="crudo"),
    it(158, "Lagarto de res", "carne", state="crudo"),
    it(160, "Muchacho redondo de res", "carne", state="crudo"),
    it(163, "Pulpa negra de res", "carne", state="crudo"),
    it(165, "Solomo de res", "carne", state="crudo"),
    it(154, "Carne molida de res", "carne", state="crudo", measure="1 porción ≈ 120 g"),
    it(116, "Hígado de cerdo", "carne", state="crudo"),
    it(89, "Hígado de pollo", "carne", state="crudo"),
    it(118, "Jamón cocido", "carne", state="procesado", portion=(20, 100), measure="2 láminas ≈ 40 g", yield_factor=1.0),
    it(122, "Jamón serrano", "carne", state="procesado", portion=(20, 80), measure="2 láminas ≈ 30 g", yield_factor=1.0),
    # --- Pescados y mariscos (14) ---
    it(203, "Corvina", "pescado", state="crudo"),
    it(218, "Merluza", "pescado", state="crudo"),
    it(222, "Pargo", "pescado", state="crudo"),
    it(207, "Jurel", "pescado", state="crudo"),
    it(232, "Sardinas", "pescado", state="crudo", portion=(60, 200)),
    it(233, "Sardinas enlatadas", "pescado", state="enlatado", portion=(60, 200), yield_factor=1.0),
    it(240, "Trucha arcoíris", "pescado", state="crudo"),
    it(187, "Bacalao", "pescado", state="crudo"),
    it(244, "Camarones", "pescado", state="crudo", portion=(60, 200)),
    it(249, "Langostinos", "pescado", state="crudo", portion=(60, 200)),
    it(243, "Calamares", "pescado", state="crudo", portion=(60, 200)),
    it(253, "Pulpo", "pescado", state="crudo", portion=(60, 200)),
    it(242, "Almejas", "pescado", state="crudo", portion=(60, 200)),
    it(245, "Cangrejos enlatados", "pescado", state="enlatado", portion=(60, 200), yield_factor=1.0),
    # --- Huevos (3) ---
    it(255, "Huevo de gallina", "huevo", state="crudo", portion=(50, 150)),
    it(256, "Clara de huevo", "huevo", state="crudo", portion=(60, 200), measure="3 claras ≈ 100 g"),
    it(257, "Yema de huevo", "huevo", state="crudo", portion=(10, 60), measure="1 yema ≈ 17 g"),
    # --- Lacteos (12) ---
    it(266, "Leche completa de vaca", "lacteo", state="procesado", portion=(150, 400), measure="1 vaso ≈ 240 ml"),
    it(267, "Leche descremada de vaca", "lacteo", state="procesado", portion=(150, 400), measure="1 vaso ≈ 240 ml"),
    it(268, "Leche en polvo completa", "lacteo", state="procesado", portion=(10, 60), measure="2 cucharadas ≈ 20 g"),
    it(269, "Leche en polvo descremada", "lacteo", state="procesado", portion=(10, 60), measure="2 cucharadas ≈ 20 g"),
    it(304, "Yogur natural completo", "lacteo", state="procesado", portion=(100, 300), measure="1 pote ≈ 150 g"),
    it(305, "Yogur natural descremado", "lacteo", state="procesado", portion=(100, 300), measure="1 pote ≈ 150 g"),
    it(281, "Queso blanco duro completo", "lacteo", portion=(20, 100), measure="1 lámina ≈ 30 g"),
    it(282, "Queso blanco duro descremado", "lacteo", portion=(20, 100), measure="1 lámina ≈ 30 g"),
    it(292, "Queso guayanés", "lacteo", portion=(20, 100), measure="1 trozo ≈ 40 g"),
    it(297, "Requesón", "lacteo", portion=(20, 120), measure="2 cucharadas ≈ 40 g"),
    it(294, "Queso mozzarella", "lacteo", portion=(20, 100), measure="1 lámina ≈ 30 g"),
    it(290, "Queso de mano", "lacteo", portion=(20, 100), measure="1 trozo ≈ 40 g"),
    # --- Vegetales (20) ---
    it(353, "Acelga", "vegetal", state="crudo"),
    it(375, "Espinaca", "vegetal", state="crudo"),
    it(379, "Lechuga", "vegetal", state="crudo"),
    it(391, "Repollo blanco", "vegetal", state="crudo"),
    it(366, "Brócoli", "vegetal", state="crudo"),
    it(369, "Coliflor", "vegetal", state="crudo"),
    it(400, "Zanahoria", "vegetal", state="crudo"),
    it(395, "Tomate", "vegetal", state="crudo"),
    it(368, "Cebolla", "vegetal", state="crudo"),
    it(359, "Ajoporro", "vegetal", state="crudo"),
    it(384, "Pimentón rojo", "vegetal", state="crudo"),
    it(385, "Pimentón verde", "vegetal", state="crudo"),
    it(364, "Berenjena", "vegetal", state="crudo"),
    it(362, "Auyama", "vegetal", state="crudo"),
    it(371, "Chayota", "vegetal", state="crudo"),
    it(382, "Pepino", "vegetal", state="crudo"),
    it(397, "Vainita", "vegetal", state="crudo"),
    it(361, "Apio España", "vegetal", state="crudo"),
    it(376, "Hongos", "vegetal", state="crudo", measure="1 taza ≈ 70 g"),
    it(358, "Ajo", "vegetal", state="crudo", portion=(2, 15), measure="1 diente ≈ 3 g"),
    # --- Frutas (16) ---
    it(493, "Uva", "fruta", state="crudo", portion=(80, 250)),
    it(474, "Piña", "fruta", state="crudo", edible=0.6, measure="1 rodaja ≈ 100 g"),
    it(441, "Lechosa", "fruta", state="crudo", edible=0.7, measure="1 taza ≈ 150 g"),
    it(462, "Naranja", "fruta", state="crudo", edible=0.75, measure="1 unidad ≈ 180 g"),
    it(446, "Mandarina", "fruta", state="crudo", edible=0.75, measure="1 unidad ≈ 90 g"),
    it(448, "Mango", "fruta", state="crudo", edible=0.7, measure="1 unidad ≈ 200 g"),
    it(434, "Guayaba", "fruta", state="crudo", edible=0.9, measure="1 unidad ≈ 100 g"),
    it(428, "Fresa", "fruta", state="crudo", edible=1.0, measure="1 taza ≈ 150 g"),
    it(451, "Manzana criolla", "fruta", state="crudo", edible=0.85, measure="1 unidad ≈ 180 g"),
    it(452, "Manzana importada", "fruta", state="crudo", edible=0.85, measure="1 unidad ≈ 180 g"),
    it(471, "Pera", "fruta", state="crudo", edible=0.85, measure="1 unidad ≈ 170 g"),
    it(458, "Melón", "fruta", state="crudo", edible=0.6, measure="1 rodaja ≈ 150 g"),
    it(487, "Semeruco", "fruta", state="crudo", edible=1.0, measure="1 taza ≈ 100 g"),
    it(476, "Plátano maduro", "fruta", state="crudo", edible=0.65, measure="1 unidad ≈ 120 g"),
    it(480, "Plátano verde", "fruta", state="crudo", edible=0.65, measure="1 unidad ≈ 150 g"),
    it(421, "Coco maduro", "fruta", state="crudo", portion=(20, 80), edible=0.5, measure="1 taza rallado ≈ 80 g"),
    # --- Grasas (8) ---
    it(540, "Aceite de girasol", "grasa", state="procesado", portion=(5, 25)),
    it(542, "Aceite de oliva", "grasa", state="procesado", portion=(5, 25)),
    it(541, "Aceite de maíz", "grasa", state="procesado", portion=(5, 25)),
    it(545, "Aceite de soya", "grasa", state="procesado", portion=(5, 25)),
    it(549, "Mantequilla con sal", "grasa", state="procesado", portion=(5, 25)),
    it(551, "Mantequilla sin sal", "grasa", state="procesado", portion=(5, 25)),
    it(552, "Margarina suave", "grasa", state="procesado", portion=(5, 25)),
    it(354, "Aguacate", "grasa", state="crudo", portion=(30, 150), edible=0.7, measure="1/2 unidad ≈ 100 g", tags=("grasa-saludable", "vegano")),
    # --- Frutos secos (5) ---
    it(645, "Maní tostado", "fruto_seco", state="procesado"),
    it(642, "Almendra", "fruto_seco", state="crudo"),
    it(647, "Nuez", "fruto_seco", state="crudo"),
    it(646, "Merey (nuez)", "fruto_seco", state="crudo"),
    it(649, "Pistacho", "fruto_seco", state="crudo"),
    # --- Preparaciones (18) ---
    it(497, "Arepa con carne mechada", "preparacion", portion=(120, 350), measure="1 arepa ≈ 180 g", tags=("sin-gluten",)),
    it(500, "Arepa con pollo", "preparacion", portion=(120, 350), measure="1 arepa ≈ 180 g", tags=("sin-gluten",)),
    it(501, "Arepa con queso guayanés", "preparacion", portion=(120, 350), measure="1 arepa ≈ 180 g", tags=("sin-gluten", "vegetariano")),
    it(503, "Cachapa", "preparacion", portion=(100, 300), measure="1 unidad ≈ 150 g", tags=("sin-gluten",)),
    it(506, "Casabe", "preparacion", state="procesado", portion=(30, 120), measure="1 torta ≈ 60 g", tags=("sin-gluten", "vegano")),
    it(508, "Cotufa", "preparacion", state="procesado", portion=(20, 80), measure="3 tazas ≈ 30 g", tags=("sin-gluten", "vegano")),
    it(511, "Empanada de carne", "preparacion", portion=(80, 250), measure="1 empanada ≈ 100 g", tags=("sin-gluten",)),
    it(510, "Empanada de caraota", "preparacion", portion=(80, 250), measure="1 empanada ≈ 100 g", tags=("sin-gluten", "vegano")),
    it(513, "Empanada de queso", "preparacion", portion=(80, 250), measure="1 empanada ≈ 100 g", tags=("sin-gluten", "vegetariano")),
    it(517, "Hallaca criolla", "preparacion", portion=(150, 400), measure="1 hallaca ≈ 250 g", tags=("sin-gluten",)),
    it(518, "Hamburguesa con queso", "preparacion", portion=(150, 350), measure="1 unidad ≈ 220 g"),
    it(528, "Pabellón", "preparacion", portion=(200, 500), measure="1 plato ≈ 350 g", tags=("sin-gluten",)),
    it(521, "Hervido de gallina", "preparacion", portion=(200, 500), measure="1 plato ≈ 350 ml", tags=("sin-gluten",)),
    it(523, "Hervido de res", "preparacion", portion=(200, 500), measure="1 plato ≈ 350 ml", tags=("sin-gluten",)),
    it(529, "Papas fritas", "preparacion", portion=(80, 250), tags=("sin-gluten", "vegano")),
    it(531, "Plátano maduro frito", "preparacion", portion=(60, 200), tags=("sin-gluten", "vegano")),
    it(533, "Tostones de plátano verde", "preparacion", portion=(60, 200), tags=("sin-gluten", "vegano")),
    it(505, "Carne mechada frita", "preparacion", portion=(80, 250), tags=("sin-gluten",)),
]


def parse_float(value: str | None) -> float | None:
    if value is None or value == "":
        return None
    return float(value)


def build(raw_path: Path, out_path: Path) -> int:
    rows = list(csv.DictReader(raw_path.open(encoding="utf-8")))
    by_code = {int(row["tca_code"]): row for row in rows}

    missing = [item.code for item in ITEMS if item.code not in by_code]
    if missing:
        print(f"Codigos inexistentes en la extraccion: {missing}", file=sys.stderr)
        return 1

    used_ids: set[str] = set()
    foods: list[FoodItem] = []
    warnings: list[str] = []

    for curated in ITEMS:
        row = by_code[curated.code]
        defaults = DEFAULTS[curated.category]

        kcal = parse_float(row["kcal"])
        protein = parse_float(row["protein_g"])
        fat = parse_float(row["fat_g"])
        carbs = parse_float(row["carbs_avail_g"])
        if carbs is None:
            carbs = parse_float(row["carbs_total_g"])
        fiber = parse_float(row["fiber_g"])

        if kcal is None or protein is None or fat is None or carbs is None:
            print(f"Nutrientes incompletos en el codigo {curated.code} ({curated.name})", file=sys.stderr)
            return 1

        nutrition = NutritionPer100g(
            energy_kcal=round(kcal, 2),
            protein_g=round(protein, 2),
            fat_g=round(fat, 2),
            carbs_g=round(carbs, 2),
            fiber_g=round(fiber, 2) if fiber is not None else None,
        )
        deviation = energy_deviation(nutrition)
        if deviation > 0.2:
            warnings.append(
                f"{curated.name}: energia declarada {nutrition.energy_kcal} kcal vs "
                f"estimada {4 * protein + 4 * carbs + 9 * fat:.0f} kcal ({deviation:.0%})"
            )

        food_id = slugify(curated.name)
        suffix = 2
        base_id = food_id
        while food_id in used_ids:
            food_id = f"{base_id}-{suffix}"
            suffix += 1
        used_ids.add(food_id)

        portion = curated.portion or defaults["portion"]
        tags = set(curated.tags)
        if protein >= 10:
            tags.add("fuente-de-proteina")
        if fiber is not None and fiber >= 6:
            tags.add("alto-en-fibra")
        if fat >= 20:
            tags.add("alto-en-grasa")
        if carbs >= 50:
            tags.add("alto-en-carbohidratos")
        if curated.code not in NON_VEGAN_CODES:
            if curated.category in VEGAN_CATEGORIES or curated.category == "cereal":
                tags.add("vegano")
            elif curated.category in VEGETARIAN_CATEGORIES:
                tags.add("vegetariano")

        foods.append(
            FoodItem(
                id=food_id,
                name=curated.name,
                category=curated.category,  # type: ignore[arg-type]
                preparation_state=curated.state,  # type: ignore[arg-type]
                meal_slots=list(defaults["slots"]),  # type: ignore[arg-type]
                nutrition_per_100g=nutrition,
                portion_bounds_g=PortionBounds(min_g=portion[0], max_g=portion[1]),
                edible_fraction=curated.edible if curated.edible is not None else defaults["edible"],  # type: ignore[arg-type]
                household_measure=curated.measure or defaults["measure"],  # type: ignore[arg-type]
                yield_factor=curated.yield_factor if curated.yield_factor is not None else defaults["yield"],  # type: ignore[arg-type]
                tags=sorted(tags),
                source=FoodSource(code=curated.code, page=int(row["page"])),
            )
        )

    catalog = FoodCatalog(
        version="1.0.0",
        description=(
            "Catalogo curado de alimentos para planificacion semanal verificable. "
            "Valores por 100 g de parte comestible, INN Venezuela, revision 2012."
        ),
        items=foods,
    )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(catalog.model_dump(mode="json"), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    print(f"Catalogo escrito en {out_path}")
    print(f"  alimentos: {len(catalog.items)}")
    for category, items in catalog.by_category().items():
        print(f"    {category:12} {len(items):>3}")
    print(f"  ids unicos: {len({food.id for food in catalog.items})}")
    print(f"  advertencias de energia (>20%): {len(warnings)}")
    for warning in warnings:
        print(f"    - {warning}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw", type=Path, default=RAW_PATH)
    parser.add_argument("--out", type=Path, default=OUT_PATH)
    args = parser.parse_args(argv)
    return build(args.raw, args.out)


if __name__ == "__main__":
    raise SystemExit(main())

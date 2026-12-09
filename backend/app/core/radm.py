"""Constantes nutricionales compartidas por validador y optimizador.

Rangos Aceptables de Distribucion de Macronutrientes (RADM) para adultos
(>= 19 anos), expresados como porcentaje de la energia total diaria.
Fuente: VAREN 2018, Tablas 2, 6, 7, 8 y 9 (pp. 16-23).
"""

from __future__ import annotations

RADM: dict[str, tuple[float, float]] = {
    "protein": (10.0, 35.0),
    "fat": (20.0, 35.0),
    "carbs": (45.0, 65.0),
}

RADM_SOURCE = "VAREN 2018, Tablas 2, 6, 7, 8 y 9 (pp. 16-23)"
ENERGY_WARNING_THRESHOLD = 0.20

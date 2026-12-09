# NutriPlan

Planificacion nutricional semanal personalizada y verificable para adultos activos.

Repositorio monorepo con backend FastAPI, catalogo de alimentos derivado de la
Tabla de Composicion de Alimentos (INN Venezuela, revision 2012) y, mas adelante,
frontend React.

## Estructura

```text
backend/     API FastAPI (Python 3.12+, Pydantic v2)
data/        catalogo curado y datos crudos de extraccion
docs/        referencias bibliograficas
scripts/     extraccion y validacion del catalogo
frontend/    React + Vite + TS (Fase 5)
```

## Arranque local

```bash
cd backend
uv sync
uv run pytest
uv run uvicorn app.main:app --reload
```

API en `http://localhost:8000` y documentacion en `http://localhost:8000/docs`.

## Catalogo

`data/catalog.json` contiene 150 alimentos curados a partir de la Tabla de
Composicion de Alimentos del INN (revision 2012). Cada alimento declara valores
por 100 g de parte comestible, estado de preparacion, porciones, momento del dia
y metadatos de rendimiento.

```bash
uv run --project backend python scripts/extract_tca2012.py
uv run --project backend python scripts/build_catalog.py
uv run --project backend python scripts/validate_catalog.py
```

El extractor genera `data/raw/tca2012_extracted.csv` (662 alimentos) y
`data/raw/tca2012_issues.csv` con las filas que requieren revision manual.

## Endpoints (Fase 1)

| Metodo | Ruta | Descripcion |
|---|---|---|
| GET | `/health` | Estado del servicio |
| GET | `/foods` | Listado con filtros `category`, `meal_slot`, `tag`, `q`, `offset`, `limit` |
| GET | `/foods/search?q=` | Busqueda por nombre o etiqueta (ignora tildes) |
| GET | `/foods/{food_id}` | Detalle de un alimento |

## Pruebas

```bash
cd backend
uv run pytest        # 19 pruebas
uv run ruff check .
uv run mypy app
```

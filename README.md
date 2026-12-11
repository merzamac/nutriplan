# NutriPlan

Planificacion nutricional semanal personalizada y verificable para adultos activos.

Repositorio monorepo con backend FastAPI, catalogo de alimentos derivado de la
Tabla de Composicion de Alimentos (INN Venezuela, revision 2012) y frontend React.

## Estructura

```text
backend/     API FastAPI (Python 3.12+, Pydantic v2)
data/        catalogo curado, datos crudos y casos de evaluacion
docs/        referencias bibliograficas
scripts/     extraccion, validacion y comparacion de modelos
frontend/    React 19 + Vite + TypeScript + Tailwind (Fase 5)
```

## Arranque local

```bash
cp .env.example .env       # completar GEMINI_API_KEY y/o OPENROUTER_API_KEY
cd backend
uv sync
uv run pytest
uv run uvicorn app.main:app --reload
```

### Arranque con Docker Compose (API + MongoDB local)

```bash
docker compose up --build
```

API en `http://localhost:8000` y documentacion en `http://localhost:8000/docs`.

### Frontend (Fase 5)

El frontend vive en `frontend/` y consume la API mediante tipos generados desde
OpenAPI. Incluye tres vistas: solicitud en lenguaje natural, revision HITL del
perfil y plan semanal con el reporte del verificador.

```bash
cd frontend
npm install
npm run dev          # http://localhost:5173
npm run typecheck
npm run lint
npm test
npm run build
```

E2E con Playwright (requiere backend en `:8000` y `npx playwright install chromium`):

```bash
npm run test:e2e
# o reutilizar Microsoft Edge en Windows
PW_CHANNEL=msedge npm run test:e2e
```

`VITE_API_BASE_URL` permite apuntar a otra API (por defecto
`http://localhost:8000`). Para regenerar los tipos desde una API en ejecucion:

```bash
curl http://localhost:8000/openapi.json -o openapi.json
npm run generate:types
```

Si no hay claves de LLM configuradas, la interfaz ofrece el **modo demo**: una
interpretacion local y determinista que permite recorrer el flujo completo sin
inventar datos nutricionales (el perfil queda marcado como demo).

## Configuracion del interprete

Los modelos disponibles se declaran en `.env`, como lista blanca separada por
comas. La API solo acepta modelos declarados; un modelo desconocido responde
`422` con la lista permitida.

```env
LLM_PROVIDER=gemini
GEMINI_API_KEY=
GEMINI_MODELS=gemini-2.5-flash,gemini-2.5-pro
GEMINI_DEFAULT_MODEL=gemini-2.5-flash

OPENROUTER_API_KEY=
OPENROUTER_MODELS=openrouter/free,google/gemma-4-31b-it:free
OPENROUTER_DEFAULT_MODEL=openrouter/free
```

Si el proveedor elegido no tiene API key, la app arranca igual y el endpoint de
interpretacion responde `503` con un mensaje claro. Los tests no necesitan red
ni claves: usan un interprete falso y transportes HTTP simulados.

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

## Endpoints

### Fase 1 - Catalogo

| Metodo | Ruta | Descripcion |
|---|---|---|
| GET | `/health` | Estado del servicio |
| GET | `/api/v1/foods` | Listado con filtros `category`, `meal_slot`, `tag`, `q`, `offset`, `limit` |
| GET | `/api/v1/foods/search?q=` | Busqueda por nombre o etiqueta (ignora tildes) |
| GET | `/api/v1/foods/{food_id}` | Detalle de un alimento |

### Fase 2 - Interprete de solicitudes

| Metodo | Ruta | Descripcion |
|---|---|---|
| GET | `/api/v1/requests/models` | Modelos declarados por proveedor y si estan configurados |
| POST | `/api/v1/requests/interpret` | Interpreta texto libre; guarda perfil, reporte y auditoria |
| GET | `/api/v1/requests/{id}` | Recupera una solicitud con su traza cruda |
| PATCH | `/api/v1/requests/{id}/confirm` | Revision humana; devuelve `409` si ya fue confirmada |

El flujo es `interpret -> revision -> confirm`. El perfil interpretado es
inmutable: la confirmacion guarda un `confirmed_profile` aparte junto con
`reviewed_by` y `confirmed_at`. Cada respuesta del LLM se audita con proveedor,
modelo solicitado/resuelto, modo de salida estructurada, tokens, latencia,
hash del snapshot de modelos y respuesta cruda.

### Validacion determinista

El validador no llama a ningun LLM ni rellena datos faltantes. Verifica:

- energia declarada vs. estimada con factores de Atwater (advertencia al 20 %);
- distribucion de macros contra el RADM de adultos del VAREN 2018;
- anclaje de terminos del usuario contra el catalogo (`resolved`, `ambiguous`,
  `unresolved`);
- presencia de kcal objetivo y ambiguedades que exigen revision humana.

### Fase 3 - Optimizador MILP

| Metodo | Ruta | Descripcion |
|---|---|---|
| POST | `/api/v1/plans` | Genera un plan semanal desde `request_id` confirmado o `profile` directo |
| GET | `/api/v1/plans` | Lista planes guardados (filtro opcional `request_id`) |
| GET | `/api/v1/plans/{plan_id}` | Recupera un plan semanal con sus metadatos del solver |

El modelo en Pyomo + HiGHS (`appsi_highs`) optimiza 7 dias x 4 comidas respetando energia, macronutrientes (o RADM del VAREN 2018 cuando no se fijan gramos), limites de porcion, compatibilidad de momento del dia, exclusiones, preferencias y variedad semanal. Reporta explicitamente los estados `optimal`, `infeasible`, `time_limit` y `error`. El objetivo penaliza suavemente el gramaje de alimentos procesados/enlatados y de la categoria `preparacion` (`SOLVER_PROCESSED_PENALTY`, por defecto `1.0`) para desincentivar productos industrializados, sin alterar la factibilidad.

### Fase 4 - Verificador Independiente

| Metodo | Ruta | Descripcion |
|---|---|---|
| POST | `/api/v1/plans/verify` | Audita un `WeeklyPlan` enviado directamente y devuelve `VerificationReport` |
| POST | `/api/v1/plans/{plan_id}/verify` | Re-verifica un plan guardado y actualiza su reporte |
| GET | `/api/v1/plans/{plan_id}/verification` | Recupera el reporte de verificacion del plan |

Implementado en Python puro (`app/verifier/`) sin importar `pyomo`, `highspy`, `optimizer` ni `interpreter`. Recalcula energia y macronutrientes directamente desde `data/catalog.json` y audita estructura, consistencia aritmetica, metas/RADM, exclusiones, porciones, `meal_slots`, variedad semanal, limites de frecuencia y estados sin solucion (`infeasible_proven` vs `time_limit_no_solution`). Cuando el plan declara `request_id`, la regla `profile_provenance` exige que la solicitud exista, este `confirmed` y que su `confirmed_profile` coincida con el perfil del plan; las preferencias se auditan como reglas blandas y se reportan como advertencias.

## Pruebas

```bash
cd backend
uv run pytest            # pruebas locales, sin red ni API keys
uv run pytest -m live    # comparacion real; requiere API keys
uv run ruff check .
uv run mypy app tests
```

## Evaluacion experimental (Fase 6)

`data/evaluation/cases_40.json` contiene el banco de 40 solicitudes sinteticas:
10 completas, 10 ambiguas, 10 con datos faltantes y 10 incompatibles. Cada caso
incluye su perfil de referencia (*ground truth*) y el resultado esperado.

`scripts/run_evaluation.py` ejecuta el banco, mide tiempos por etapa y guarda
`evaluation_runs` en MongoDB (si esta disponible) y exportaciones JSON/CSV en
`data/evaluation/runs/`:

```bash
# Modo reproducible sin red ni claves: optimiza los perfiles de referencia
uv run --project backend python scripts/run_evaluation.py

# Evaluacion real del interprete LLM
uv run --project backend python scripts/run_evaluation.py \
  --interpreter llm --provider gemini --model gemini-2.5-flash

# Prueba de humo determinista del pipeline completo
uv run --project backend python scripts/run_evaluation.py --interpreter mock

# Forzar fallo si algun caso no cumple la expectativa (util en CI)
uv run --project backend python scripts/run_evaluation.py --fail-on-mismatch
```

Metricas agregadas: fidelidad de interpretacion, tasa de planes optimos y
verificados, deteccion de ambiguedades/datos faltantes/infactibilidad y tiempos
medios de interpretacion, optimizacion y verificacion. La corrida de referencia
queda versionada en `data/evaluation/reference_run.json` y `.csv`.

## Comparacion de modelos (Fase 6)

`data/evaluation/requests_golden.json` define casos con su perfil esperado.
`scripts/compare_llms.py` ejecuta cada modelo configurado y produce una matriz
de aciertos para la defensa de la tesis:

```bash
uv run --project backend python scripts/compare_llms.py \
  --provider gemini --model gemini-2.5-flash \
  --provider openrouter --model openrouter/free
```

## CI/CD y Despliegue en AWS

- **CI (`.github/workflows/ci.yml`):** ejecuta `ruff`, `mypy --strict`, `pytest`, validacion de `data/catalog.json`, build/smoke test Docker y verificacion condicional del frontend.
- **CD (`.github/workflows/cd.yml`):** autenticado mediante **GitHub OIDC** hacia AWS, publica la imagen en **Amazon ECR**, despliega el stack CloudFormation (`infra/app-stack.yaml` con **AWS Lambda Function URL** + **S3/CloudFront**) y sincroniza el frontend. El disparo automatico tras CI esta desactivado hasta configurar AWS; por ahora se ejecuta con `workflow_dispatch`.
- Guia de configuracion inicial: [docs/aws-deploy.md](docs/aws-deploy.md).

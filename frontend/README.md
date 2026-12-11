# NutriPlan Frontend

Interfaz web del TEG: solicitud en lenguaje natural, revision HITL del perfil y
plan semanal auditado por el verificador independiente.

## Stack

- React 19 + TypeScript + Vite
- Tailwind CSS 4
- Tipos OpenAPI generados con `openapi-typescript`
- Pruebas con Vitest + Testing Library

## Comandos

```bash
npm install
npm run dev          # http://localhost:5173
npm run typecheck
npm run lint
npm test
npm run test:e2e      # requiere backend en :8000 y navegador instalado
npm run build
```

La API se configura con `VITE_API_BASE_URL` (por defecto
`http://localhost:8000`). Para regenerar `src/api/schema.d.ts`:

```bash
curl http://localhost:8000/openapi.json -o openapi.json
npm run generate:types
```

## Flujo

1. **Solicitud:** texto libre; el LLM propone un perfil o se usa el modo demo.
2. **Revision:** el profesional ajusta metas y restricciones (HITL) y confirma.
3. **Plan:** se genera la semana con el optimizador MILP y se muestra el
   reporte PASS/FAIL del verificador, con opcion de re-verificar.

from fastapi import FastAPI

from app.api.foods import router as foods_router

app = FastAPI(
    title="NutriPlan API",
    description="Planificacion nutricional semanal personalizada y verificable",
    version="0.1.0",
)

app.include_router(foods_router)


@app.get("/health", tags=["sistema"])
def health_check() -> dict[str, str]:
    return {"status": "ok"}

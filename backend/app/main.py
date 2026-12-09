from fastapi import FastAPI

from app.api.foods import router as foods_router
from app.api.plans import router as plans_router
from app.api.requests import router as requests_router

app = FastAPI(
    title="NutriPlan API",
    description="Planificacion nutricional semanal personalizada y verificable",
    version="0.1.0",
)

app.include_router(foods_router, prefix="/api/v1")
app.include_router(requests_router, prefix="/api/v1")
app.include_router(plans_router, prefix="/api/v1")


@app.get("/health", tags=["sistema"])
def health_check() -> dict[str, str]:
    return {"status": "ok"}

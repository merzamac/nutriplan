from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    """Configuracion de la aplicacion, leida de variables de entorno o .env."""

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "local"
    catalog_path: Path = PROJECT_ROOT / "data" / "catalog.json"
    mongo_uri: str = "mongodb://localhost:27017"
    mongo_db_name: str = "nutriplan"
    solver_time_limit_sec: int = 60


settings = Settings()

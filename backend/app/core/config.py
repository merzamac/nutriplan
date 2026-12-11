from __future__ import annotations

import hashlib
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[3]

Provider = Literal["gemini", "openrouter"]
StorageBackend = Literal["json", "mongo"]
SolverName = Literal["appsi_highs"]


class Settings(BaseSettings):
    """Configuracion de la aplicacion, leida de variables de entorno o .env.

    Las listas de modelos se declaran separadas por comas, por ejemplo:

        GEMINI_MODELS=gemini-2.5-flash,gemini-2.5-pro
        OPENROUTER_MODELS=openrouter/free,google/gemma-4-31b-it:free

    La lista actua como lista blanca: la API solo acepta modelos declarados.
    """

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "local"
    storage_backend: StorageBackend = "json"
    cors_origins: Annotated[list[str], NoDecode] = ["http://localhost:5173"]
    catalog_path: Path = PROJECT_ROOT / "data" / "catalog.json"
    requests_path: Path = PROJECT_ROOT / "data" / "requests"
    plans_path: Path = PROJECT_ROOT / "data" / "plans"
    mongo_uri: str = "mongodb://localhost:27017"
    mongo_db_name: str = "nutriplan"

    llm_provider: Provider = "gemini"
    gemini_api_key: SecretStr | None = None
    gemini_models: Annotated[list[str], NoDecode] = [
        "gemini-2.5-flash",
        "gemini-2.5-pro",
    ]
    gemini_default_model: str | None = None

    openrouter_api_key: SecretStr | None = None
    openrouter_models: Annotated[list[str], NoDecode] = [
        "openrouter/free",
        "google/gemma-4-31b-it:free",
    ]
    openrouter_default_model: str | None = None
    openrouter_app_name: str = "NutriPlan-UC"

    llm_timeout_sec: int = 60
    llm_max_retries: int = 1
    llm_max_output_tokens: int = 1500
    max_request_chars: int = 4000
    solver_time_limit_sec: int = 30
    solver_mip_gap: float = Field(default=0.05, ge=0, le=0.5)
    solver_name: SolverName = "appsi_highs"
    solver_processed_penalty: float = Field(default=1.0, ge=0, le=5)
    max_repetitions_per_food: int = Field(default=4, ge=1, le=21)
    min_items_per_meal: int = Field(default=2, ge=0, le=5)
    max_items_per_meal: int = Field(default=4, ge=1, le=6)

    @field_validator("catalog_path", "requests_path", "plans_path", mode="after")
    @classmethod
    def resolve_path(cls, value: Path) -> Path:
        if value.is_absolute():
            return value
        return (PROJECT_ROOT / value).resolve()

    @field_validator("gemini_models", "openrouter_models", "cors_origins", mode="before")
    @classmethod
    def split_csv(cls, value: object) -> object:
        if isinstance(value, str):
            items = (item.strip() for item in value.split(","))
            return [item for item in items if item]
        return value

    @field_validator("gemini_models", "openrouter_models", "cors_origins")
    @classmethod
    def dedupe(cls, value: list[str]) -> list[str]:
        seen: set[str] = set()
        ordered: list[str] = []
        for model in value:
            if model not in seen:
                seen.add(model)
                ordered.append(model)
        return ordered

    @model_validator(mode="after")
    def check_model_lists(self) -> Settings:
        if self.min_items_per_meal > self.max_items_per_meal:
            raise ValueError("MIN_ITEMS_PER_MEAL no puede superar MAX_ITEMS_PER_MEAL")
        for provider in ("gemini", "openrouter"):
            models: list[str] = getattr(self, f"{provider}_models")
            if not models:
                raise ValueError(f"{provider.upper()}_MODELS no puede estar vacia")
            default: str | None = getattr(self, f"{provider}_default_model")
            if default is None:
                setattr(self, f"{provider}_default_model", models[0])
            elif default not in models:
                raise ValueError(
                    f"{provider.upper()}_DEFAULT_MODEL ({default}) no esta en "
                    f"{provider.upper()}_MODELS"
                )
        return self

    def models_for(self, provider: Provider) -> list[str]:
        return list(getattr(self, f"{provider}_models"))

    def default_model_for(self, provider: Provider) -> str:
        return str(getattr(self, f"{provider}_default_model"))

    def api_key_for(self, provider: Provider) -> str | None:
        secret: SecretStr | None = getattr(self, f"{provider}_api_key")
        if secret is None:
            return None
        value = secret.get_secret_value().strip()
        return value or None

    def is_configured(self, provider: Provider) -> bool:
        return self.api_key_for(provider) is not None

    def models_snapshot_hash(self, provider: Provider) -> str:
        joined = "\n".join(sorted(self.models_for(provider)))
        return hashlib.sha1(joined.encode("utf-8")).hexdigest()


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()

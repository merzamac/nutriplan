"""Dependencias compartidas de la API."""

from __future__ import annotations

from app.core.config import Settings, settings
from app.interpreter.factory import InterpreterFactory, SettingsInterpreterFactory
from app.repositories.food_repository import FoodRepository, JsonFoodRepository
from app.repositories.request_repository import JsonRequestRepository, RequestRepository

_food_repository: FoodRepository | None = None
_request_repository: RequestRepository | None = None
_interpreter_factory: InterpreterFactory | None = None


def get_settings() -> Settings:
    return settings


def get_food_repository() -> FoodRepository:
    global _food_repository
    if _food_repository is None:
        _food_repository = JsonFoodRepository(settings.catalog_path)
    return _food_repository


def get_request_repository() -> RequestRepository:
    global _request_repository
    if _request_repository is None:
        _request_repository = JsonRequestRepository(settings.requests_path)
    return _request_repository


def get_interpreter_factory() -> InterpreterFactory:
    global _interpreter_factory
    if _interpreter_factory is None:
        _interpreter_factory = SettingsInterpreterFactory(settings)
    return _interpreter_factory

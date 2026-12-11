"""Dependencias compartidas de la API."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import Depends
from pymongo import MongoClient
from pymongo.database import Database

from app.core.config import Settings, settings
from app.interpreter.factory import InterpreterFactory, SettingsInterpreterFactory
from app.optimizer.weekly import WeeklyPlanOptimizer
from app.repositories.food_repository import FoodRepository, JsonFoodRepository
from app.repositories.mongo_repository import (
    MongoFoodRepository,
    MongoPlanRepository,
    MongoRequestRepository,
)
from app.repositories.plan_repository import JsonPlanRepository, PlanRepository
from app.repositories.request_repository import JsonRequestRepository, RequestRepository
from app.verifier.audit import PlanVerifier

_mongo_client: MongoClient[dict[str, Any]] | None = None
_food_repository: FoodRepository | None = None
_request_repository: RequestRepository | None = None
_plan_repository: PlanRepository | None = None
_interpreter_factory: InterpreterFactory | None = None
_optimizer: WeeklyPlanOptimizer | None = None
_verifier: PlanVerifier | None = None


def get_settings() -> Settings:
    return settings


def get_mongo_database() -> Database[dict[str, Any]]:
    global _mongo_client
    if _mongo_client is None:
        _mongo_client = MongoClient(settings.mongo_uri, serverSelectionTimeoutMS=5000)
    return _mongo_client[settings.mongo_db_name]


def get_food_repository() -> FoodRepository:
    global _food_repository
    if _food_repository is None:
        if settings.storage_backend == "mongo":
            repo = MongoFoodRepository(get_mongo_database())
            if repo.count() == 0:
                repo.seed(JsonFoodRepository(settings.catalog_path).list(limit=None))
            _food_repository = repo
        else:
            _food_repository = JsonFoodRepository(settings.catalog_path)
    return _food_repository


def get_request_repository() -> RequestRepository:
    global _request_repository
    if _request_repository is None:
        if settings.storage_backend == "mongo":
            _request_repository = MongoRequestRepository(get_mongo_database())
        else:
            _request_repository = JsonRequestRepository(settings.requests_path)
    return _request_repository


def get_plan_repository() -> PlanRepository:
    global _plan_repository
    if _plan_repository is None:
        if settings.storage_backend == "mongo":
            _plan_repository = MongoPlanRepository(get_mongo_database())
        else:
            _plan_repository = JsonPlanRepository(settings.plans_path)
    return _plan_repository


def get_interpreter_factory() -> InterpreterFactory:
    global _interpreter_factory
    if _interpreter_factory is None:
        _interpreter_factory = SettingsInterpreterFactory(settings)
    return _interpreter_factory


def get_plan_optimizer() -> WeeklyPlanOptimizer:
    global _optimizer
    if _optimizer is None:
        _optimizer = WeeklyPlanOptimizer(
            get_food_repository(),
            time_limit_sec=settings.solver_time_limit_sec,
            mip_gap=settings.solver_mip_gap,
            solver_name=settings.solver_name,
            max_repetitions_per_food=settings.max_repetitions_per_food,
            min_items_per_meal=settings.min_items_per_meal,
            max_items_per_meal=settings.max_items_per_meal,
            processed_penalty=settings.solver_processed_penalty,
        )
    return _optimizer


def get_plan_verifier() -> PlanVerifier:
    global _verifier
    if _verifier is None:
        _verifier = PlanVerifier(
            get_food_repository(),
            requests=get_request_repository(),
            max_repetitions_per_food=settings.max_repetitions_per_food,
            min_items_per_meal=settings.min_items_per_meal,
            max_items_per_meal=settings.max_items_per_meal,
        )
    return _verifier


SettingsDep = Annotated[Settings, Depends(get_settings)]
FactoryDep = Annotated[InterpreterFactory, Depends(get_interpreter_factory)]
RequestRepositoryDep = Annotated[RequestRepository, Depends(get_request_repository)]
PlanRepositoryDep = Annotated[PlanRepository, Depends(get_plan_repository)]
FoodRepositoryDep = Annotated[FoodRepository, Depends(get_food_repository)]
OptimizerDep = Annotated[WeeklyPlanOptimizer, Depends(get_plan_optimizer)]
VerifierDep = Annotated[PlanVerifier, Depends(get_plan_verifier)]

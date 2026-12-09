"""Persistencia local de planes semanales (Fase 3).

Un archivo JSON por plan en `data/plans/`. La interfaz permite migrar a MongoDB
en la Fase 0.5 sin modificar la API.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Protocol

from app.schemas.plan import PLAN_ID_PATTERN, WeeklyPlan

_ID = re.compile(PLAN_ID_PATTERN)


class PlanRepository(Protocol):
    def save(self, plan: WeeklyPlan) -> None: ...

    def get(self, plan_id: str) -> WeeklyPlan | None: ...

    def list(
        self, *, request_id: str | None = None, limit: int = 100
    ) -> list[WeeklyPlan]: ...


class JsonPlanRepository:
    def __init__(self, directory: Path) -> None:
        self._directory = Path(directory)

    def _path(self, plan_id: str) -> Path:
        if not _ID.fullmatch(plan_id):
            raise ValueError(f"id de plan invalido: {plan_id!r}")
        return self._directory / f"{plan_id}.json"

    def save(self, plan: WeeklyPlan) -> None:
        self._directory.mkdir(parents=True, exist_ok=True)
        target = self._path(plan.id)
        temporary = target.with_suffix(".json.tmp")
        temporary.write_text(plan.model_dump_json(indent=2), encoding="utf-8")
        temporary.replace(target)

    def get(self, plan_id: str) -> WeeklyPlan | None:
        if not _ID.fullmatch(plan_id):
            return None
        path = self._path(plan_id)
        if not path.exists():
            return None
        return WeeklyPlan.model_validate_json(path.read_text(encoding="utf-8"))

    def list(
        self, *, request_id: str | None = None, limit: int = 100
    ) -> list[WeeklyPlan]:
        if not self._directory.exists():
            return []
        plans: list[WeeklyPlan] = []
        for path in self._directory.glob("plan_*.json"):
            plan = WeeklyPlan.model_validate_json(path.read_text(encoding="utf-8"))
            if request_id is None or plan.request_id == request_id:
                plans.append(plan)
        plans.sort(key=lambda plan: plan.created_at, reverse=True)
        return plans[:limit]

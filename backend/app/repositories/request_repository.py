"""Acceso a las solicitudes interpretadas.

Hoy se persiste un archivo JSON por solicitud en `data/requests/`. La interfaz
`RequestRepository` permite migrar a MongoDB en la Fase 0.5 sin tocar la API.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Protocol

from app.schemas.profile import REQUEST_ID_PATTERN, DietRequestDocument

_ID = re.compile(REQUEST_ID_PATTERN)


class RequestRepository(Protocol):
    def save(self, document: DietRequestDocument) -> None: ...

    def get(self, request_id: str) -> DietRequestDocument | None: ...

    def list(self, *, limit: int = 100) -> list[DietRequestDocument]: ...


class JsonRequestRepository:
    """Repositorio local, un archivo por solicitud."""

    def __init__(self, directory: Path) -> None:
        self._directory = Path(directory)

    def _path(self, request_id: str) -> Path:
        if not _ID.fullmatch(request_id):
            raise ValueError(f"id de solicitud invalido: {request_id!r}")
        return self._directory / f"{request_id}.json"

    def save(self, document: DietRequestDocument) -> None:
        self._directory.mkdir(parents=True, exist_ok=True)
        target = self._path(document.id)
        temporary = target.with_suffix(".json.tmp")
        temporary.write_text(document.model_dump_json(indent=2), encoding="utf-8")
        temporary.replace(target)

    def get(self, request_id: str) -> DietRequestDocument | None:
        if not _ID.fullmatch(request_id):
            return None
        path = self._path(request_id)
        if not path.exists():
            return None
        return DietRequestDocument.model_validate_json(
            path.read_text(encoding="utf-8")
        )

    def list(self, *, limit: int = 100) -> list[DietRequestDocument]:
        if not self._directory.exists():
            return []
        documents: list[DietRequestDocument] = []
        for path in self._directory.glob("req_*.json"):
            documents.append(
                DietRequestDocument.model_validate_json(
                    path.read_text(encoding="utf-8")
                )
            )
        documents.sort(key=lambda document: document.created_at, reverse=True)
        return documents[:limit]

"""API ↔ page index endpoints for the knowledge base."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query

from agentboard.api.deps import get_api_index, get_settings
from agentboard.config import Settings
from agentboard.schemas import ApiIndexConfigPayload, ApiIndexScanPayload
from agentboard.services.api_index import ApiIndexStore

router = APIRouter(prefix="/kb/api-index", tags=["knowledge"])


def _require_project(settings: Settings, project_id: str) -> dict[str, Any]:
    project = settings.project_by_id(project_id)
    if project is None:
        raise ValueError("项目不存在")
    return project


@router.get("/config")
def get_config(
    projectId: str = Query(min_length=1, max_length=80),
    settings: Settings = Depends(get_settings),
    store: ApiIndexStore = Depends(get_api_index),
) -> dict[str, Any]:
    _require_project(settings, projectId)
    return {
        "config": store.get_config(projectId),
        "defaults": store.default_config(),
        "stats": store.stats(projectId),
    }


@router.put("/config")
def save_config(
    payload: ApiIndexConfigPayload,
    settings: Settings = Depends(get_settings),
    store: ApiIndexStore = Depends(get_api_index),
) -> dict[str, Any]:
    _require_project(settings, payload.projectId)
    return {
        "ok": True,
        "config": store.save_config(payload.projectId, payload.config),
    }


@router.post("/scan")
def scan(
    payload: ApiIndexScanPayload,
    settings: Settings = Depends(get_settings),
    store: ApiIndexStore = Depends(get_api_index),
) -> dict[str, Any]:
    _require_project(settings, payload.projectId)
    return store.scan(payload.projectId, payload.config, force=payload.force)


@router.get("/search")
def search(
    projectId: str = Query(min_length=1, max_length=80),
    q: str = Query(default="", max_length=2000),
    method: str | None = Query(default=None, max_length=16),
    withPages: bool = Query(default=True),
    limit: int = Query(default=100, ge=1, le=500),
    settings: Settings = Depends(get_settings),
    store: ApiIndexStore = Depends(get_api_index),
) -> dict[str, Any]:
    _require_project(settings, projectId)
    return store.search(projectId, q, method, limit, with_pages=withPages)


@router.get("/stats")
def stats(
    projectId: str = Query(min_length=1, max_length=80),
    settings: Settings = Depends(get_settings),
    store: ApiIndexStore = Depends(get_api_index),
) -> dict[str, Any]:
    _require_project(settings, projectId)
    return {"stats": store.stats(projectId)}
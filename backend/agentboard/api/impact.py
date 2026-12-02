"""Read-only impact analysis endpoints used by the desktop workbench."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query

from agentboard.api.deps import get_settings
from agentboard.config import Settings
from agentboard.services.impact import ImpactService

router = APIRouter(prefix="/impact", tags=["impact"])


@router.get("/run")
def impact_run(
    runId: str = Query(min_length=1, max_length=200),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    return ImpactService(settings).run(runId)


@router.get("/api")
def impact_api(
    query: str = Query(min_length=1, max_length=2000),
    projectId: str | None = Query(default=None),
    method: str | None = Query(default=None),
    limit: int = Query(default=10, ge=1, le=50),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    return ImpactService(settings).api(query, projectId, method=method, limit=limit)


@router.get("/page")
def impact_page(
    pageFile: str = Query(min_length=1, max_length=2000),
    projectId: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    return ImpactService(settings).page(pageFile, projectId, limit=limit)


@router.get("/service")
def impact_service(
    service: str = Query(min_length=1, max_length=2000),
    projectId: str | None = Query(default=None),
    limit: int = Query(default=200, ge=1, le=500),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    return ImpactService(settings).service(service, projectId, limit=limit)


@router.get("/search")
def impact_search(
    query: str = Query(min_length=1, max_length=2000),
    projectId: str | None = Query(default=None),
    limit: int = Query(default=10, ge=1, le=50),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    return ImpactService(settings).search(query, projectId, limit=limit)


@router.get("/test")
def impact_test(
    caseId: str = Query(min_length=1, max_length=200),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    return ImpactService(settings).test(caseId)
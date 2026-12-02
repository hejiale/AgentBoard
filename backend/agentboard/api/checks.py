"""Project-local check presets (lint / typecheck / build / test)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query

from agentboard.api.deps import get_settings
from agentboard.config import Settings
from agentboard.schemas import CheckRunPayload
from agentboard.services.checks import CheckService

router = APIRouter(prefix="/checks", tags=["checks"])


@router.get("")
def inspect_checks(
    projectId: str | None = Query(default=None),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    return CheckService(settings).inspect(projectId)


@router.post("/run")
def run_check(
    payload: CheckRunPayload,
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    return CheckService(settings).run(
        payload.preset,
        payload.projectId,
        timeout_seconds=payload.timeoutSeconds,
    )
"""Project-local check presets (lint / typecheck / build / test)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query

from agentboard.api.deps import get_checks
from agentboard.schemas import CheckRunPayload
from agentboard.services.checks import CheckService

router = APIRouter(prefix="/checks", tags=["checks"])


@router.get("")
def inspect_checks(
    projectId: str | None = Query(default=None),
    checks: CheckService = Depends(get_checks),
) -> dict[str, Any]:
    return checks.inspect(projectId)


@router.post("/run")
def run_check(
    payload: CheckRunPayload,
    checks: CheckService = Depends(get_checks),
) -> dict[str, Any]:
    return checks.run(
        payload.preset,
        payload.projectId,
        timeout_seconds=payload.timeoutSeconds,
    )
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


@router.get("/runs")
def list_check_runs(
    projectId: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    checks: CheckService = Depends(get_checks),
) -> dict[str, Any]:
    items = checks.list_runs(projectId, limit)
    return {"runs": items, "count": len(items)}


@router.get("/runs/{run_id}")
def get_check_run(
    run_id: str,
    checks: CheckService = Depends(get_checks),
) -> dict[str, Any]:
    item = checks.get_run(run_id)
    if item is None:
        raise ValueError(f"check 运行记录不存在：{run_id}")
    return {"run": item}
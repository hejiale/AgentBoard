"""Guardrail catalog endpoint."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query

from agentboard.api.deps import get_settings
from agentboard.config import Settings
from agentboard.services.guardrails import catalog

router = APIRouter(prefix="/guardrails", tags=["guardrails"])


@router.get("")
def list_guardrails(
    projectId: str | None = Query(default=None),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    return catalog(settings, projectId)

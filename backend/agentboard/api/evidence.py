"""Evidence Bundle endpoints."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query

from agentboard.api.deps import get_checks, get_knowledge, get_settings, get_test_cases
from agentboard.config import Settings
from agentboard.services.checks import CheckService
from agentboard.services.evidence import EvidenceService
from agentboard.services.knowledge import KnowledgeStore
from agentboard.services.test_cases import TestCaseStore

router = APIRouter(prefix="/evidence", tags=["evidence"])


@router.get("/bundle")
def evidence_bundle(
    projectId: str | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
    settings: Settings = Depends(get_settings),
    checks: CheckService = Depends(get_checks),
    tests: TestCaseStore = Depends(get_test_cases),
    knowledge: KnowledgeStore = Depends(get_knowledge),
) -> dict[str, Any]:
    service = EvidenceService(
        settings,
        checks=checks,
        tests=tests,
        knowledge=knowledge,
    )
    return service.bundle(projectId, limit)

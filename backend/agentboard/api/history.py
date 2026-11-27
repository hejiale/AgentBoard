"""Backup history and rollback."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends

from agentboard.api.deps import get_backups, get_opencode
from agentboard.services.backup import BackupStore
from agentboard.services.opencode import OpenCodeService

router = APIRouter(prefix="/history", tags=["history"])


@router.get("")
def list_history(backups: BackupStore = Depends(get_backups)) -> dict[str, Any]:
    items = backups.list()
    return {"backups": items, "count": len(items)}


@router.post("/{backup_id}/rollback")
def rollback(
    backup_id: str,
    backups: BackupStore = Depends(get_backups),
    opencode: OpenCodeService = Depends(get_opencode),
) -> dict[str, Any]:
    result = backups.rollback(backup_id)
    result["reload"] = opencode.reload()
    return result
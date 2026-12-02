"""Prompt snippet / OpenCode command endpoints."""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Depends, Query

from agentboard.api.deps import get_opencode, get_prompts
from agentboard.schemas import PromptPayload
from agentboard.services.opencode import OpenCodeService
from agentboard.services.prompts import PromptStore

router = APIRouter(prefix="/prompts", tags=["prompts"])
log = logging.getLogger("agentboard.prompts")


def _apply_command(
    opencode: OpenCodeService, entry: dict[str, Any]
) -> dict[str, Any] | None:
    if entry.get("kind") != "command":
        return None
    return opencode.save_command_file(
        str(entry["commandId"]),
        str(entry["scope"]),
        entry.get("projectId") or None,
        str(entry["markdown"]),
    )


def _target_path(
    opencode: OpenCodeService, entry: dict[str, Any]
) -> str | None:
    if entry.get("kind") != "command":
        return None
    try:
        return opencode.command_path(
            str(entry["commandId"]),
            str(entry["scope"]),
            entry.get("projectId") or None,
        )
    except ValueError:
        return None


@router.get("")
def list_prompts(
    scope: str | None = Query(default=None),
    projectId: str | None = Query(default=None),
    kind: str | None = Query(default=None),
    keyword: str | None = Query(default=None),
    store: PromptStore = Depends(get_prompts),
) -> dict[str, Any]:
    items = store.list(
        scope=scope,
        project_id=projectId,
        kind=kind,
        keyword=keyword,
    )
    return {"prompts": items, "count": len(items)}


@router.post("")
def create_prompt(
    payload: PromptPayload,
    store: PromptStore = Depends(get_prompts),
    opencode: OpenCodeService = Depends(get_opencode),
) -> dict[str, Any]:
    entry = store.create(payload.model_dump())
    apply_result = None
    try:
        apply_result = _apply_command(opencode, entry)
    except Exception:
        store.delete(entry["id"])
        raise
    return {
        "ok": True,
        "prompt": {**entry, "targetPath": _target_path(opencode, entry)},
        "apply": apply_result,
    }


@router.get("/{entry_id}")
def get_prompt(
    entry_id: str,
    store: PromptStore = Depends(get_prompts),
    opencode: OpenCodeService = Depends(get_opencode),
) -> dict[str, Any]:
    entry = store.get(entry_id)
    if entry is None:
        raise ValueError("Prompt 不存在")
    return {"prompt": {**entry, "targetPath": _target_path(opencode, entry)}}


@router.put("/{entry_id}")
def update_prompt(
    entry_id: str,
    payload: PromptPayload,
    store: PromptStore = Depends(get_prompts),
    opencode: OpenCodeService = Depends(get_opencode),
) -> dict[str, Any]:
    entry = store.get(entry_id)
    if entry is None:
        raise ValueError("Prompt 不存在")
    previous = store.snapshot(entry_id)
    entry = store.update(entry_id, payload.model_dump())
    apply_result = None
    try:
        apply_result = _apply_command(opencode, entry)
    except Exception:
        log.exception("apply command failed for %s", entry_id)
        try:
            store.restore_snapshot(previous)
        except Exception:  # noqa: BLE001 - keep the apply error as the response
            log.exception("prompt DB rollback failed for %s", entry_id)
        raise
    return {
        "ok": True,
        "prompt": {**entry, "targetPath": _target_path(opencode, entry)},
        "apply": apply_result,
    }


@router.delete("/{entry_id}")
def delete_prompt(
    entry_id: str,
    store: PromptStore = Depends(get_prompts),
    opencode: OpenCodeService = Depends(get_opencode),
) -> dict[str, Any]:
    entry = store.get(entry_id)
    if entry is None:
        raise ValueError("Prompt 不存在")
    remove_result = None
    if entry.get("kind") == "command":
        remove_result = opencode.delete_command_file(
            str(entry["commandId"]),
            str(entry["scope"]),
            entry.get("projectId") or None,
        )
    store.delete(entry_id)
    return {"ok": True, "remove": remove_result}


@router.get("/{entry_id}/versions")
def list_versions(
    entry_id: str,
    store: PromptStore = Depends(get_prompts),
) -> dict[str, Any]:
    return {"versions": store.versions(entry_id)}


@router.post("/{entry_id}/versions/{version_id}/restore")
def restore_version(
    entry_id: str,
    version_id: int,
    store: PromptStore = Depends(get_prompts),
    opencode: OpenCodeService = Depends(get_opencode),
) -> dict[str, Any]:
    previous = store.snapshot(entry_id)
    entry = store.restore(entry_id, version_id)
    apply_result = None
    try:
        apply_result = _apply_command(opencode, entry)
    except Exception:
        log.exception("apply restored command failed for %s", entry_id)
        try:
            store.restore_snapshot(previous)
        except Exception:  # noqa: BLE001 - keep the apply error as the response
            log.exception("prompt DB rollback failed for %s", entry_id)
        raise
    return {
        "ok": True,
        "prompt": {**entry, "targetPath": _target_path(opencode, entry)},
        "apply": apply_result,
    }


@router.post("/{entry_id}/apply")
def apply_prompt(
    entry_id: str,
    store: PromptStore = Depends(get_prompts),
    opencode: OpenCodeService = Depends(get_opencode),
) -> dict[str, Any]:
    entry = store.get(entry_id)
    if entry is None:
        raise ValueError("Prompt 不存在")
    result = _apply_command(opencode, entry)
    return {
        "ok": True,
        "apply": result,
        "targetPath": _target_path(opencode, entry),
    }
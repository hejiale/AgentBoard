"""Backup history and rollback."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends

from agentboard.api.deps import (
    get_backups,
    get_opencode,
    get_prompts,
    get_settings,
)
from agentboard.config import Settings
from agentboard.services.backup import BackupStore
from agentboard.services.opencode import OpenCodeService
from agentboard.services.prompts import PromptStore

router = APIRouter(prefix="/history", tags=["history"])


def _overlay_targets(opencode: OpenCodeService) -> set[Path]:
    targets: set[Path] = set()
    for item in opencode._read_overlay().get("items", []):
        try:
            targets.add(Path(item.get("target", "")).resolve())
        except OSError:
            continue
    return targets


def _overlay_backups(settings: Settings, opencode: OpenCodeService) -> list[dict[str, Any]]:
    root = settings.home / "overlay-backups"
    if not root.is_dir():
        return []
    managed = _overlay_targets(opencode)
    items: list[dict[str, Any]] = []
    for stamp in sorted(root.iterdir(), reverse=True):
        if not stamp.is_dir():
            continue
        for kind, pattern in (("agents", "*.md"), ("skills", "SKILL.md")):
            base = stamp / kind
            if not base.is_dir():
                continue
            for file in sorted(base.rglob(pattern)):
                if kind == "skills":
                    if not file.is_file() or file.name != "SKILL.md":
                        continue
                    source = file.parent
                    rel = source.relative_to(base)
                else:
                    source = file
                    rel = file.relative_to(base)
                target = opencode.config_dir() / kind / rel
                try:
                    resolved = target.resolve()
                except OSError:
                    resolved = target
                if resolved in managed:
                    continue
                items.append(
                    {
                        "id": f"{stamp.name}/{kind}/{rel.as_posix()}",
                        "createdAt": stamp.name,
                        "kind": kind,
                        "rel": rel.as_posix(),
                        "path": str(target),
                        "snapshot": str(source),
                    }
                )
    return items


def _project_scope_path(settings: Settings, path: str) -> bool:
    try:
        return Path(path).resolve().is_relative_to(
            (settings.home / "projects").resolve()
        )
    except (OSError, ValueError):
        return False


def _command_project_id(
    opencode: OpenCodeService,
    settings: Settings,
    command_id: str,
    restored: list[str],
) -> str | None:
    for project in settings.projects:
        try:
            target = opencode.command_path(command_id, "project", project["id"])
        except Exception:  # noqa: BLE001 - a missing project must not break rollback
            continue
        if any(Path(item).resolve() == Path(target).resolve() for item in restored):
            return str(project["id"])
    return None


def _reconcile_commands(
    opencode: OpenCodeService,
    settings: Settings,
    prompts: PromptStore,
    entry: dict[str, Any] | None,
    restored: list[str],
) -> dict[str, Any] | None:
    """Keep prompt_entries in sync when a command file is rolled back."""
    if not entry or entry.get("op") not in {"save-command", "delete-command"}:
        return None
    scope, _, command_id = str(entry.get("label") or "").partition(":")
    if scope not in {"global", "project"} or not command_id:
        return None
    project_id: str | None = None
    if scope == "project":
        project_id = _command_project_id(opencode, settings, command_id, restored)
        if project_id is None:
            return None
    try:
        target = Path(opencode.command_path(command_id, scope, project_id))
        if target.is_file():
            status = prompts.reconcile_command_file(
                scope,
                project_id,
                command_id,
                target.read_text(encoding="utf-8"),
            )
        else:
            status = prompts.remove_command_entry(scope, project_id, command_id)
    except Exception as exc:  # noqa: BLE001 - file rollback already succeeded
        return {"commandId": command_id, "status": "error", "detail": str(exc)}
    return {
        "commandId": command_id,
        "scope": scope,
        "projectId": project_id or "",
        "status": status,
    }


@router.get("")
def list_history(backups: BackupStore = Depends(get_backups)) -> dict[str, Any]:
    items = backups.list()
    return {"backups": items, "count": len(items)}


@router.get("/overlay")
def list_overlay_backups(
    settings: Settings = Depends(get_settings),
    opencode: OpenCodeService = Depends(get_opencode),
) -> dict[str, Any]:
    items = _overlay_backups(settings, opencode)
    return {"items": items, "count": len(items)}


@router.post("/overlay/{backup_id:path}/restore")
def restore_overlay_backup(
    backup_id: str,
    settings: Settings = Depends(get_settings),
    opencode: OpenCodeService = Depends(get_opencode),
) -> dict[str, Any]:
    root = (settings.home / "overlay-backups").resolve()
    candidate = (root / backup_id).resolve()
    if root not in candidate.parents or not candidate.exists():
        raise ValueError("覆盖安全副本不存在")
    parts = candidate.relative_to(root).parts
    if len(parts) < 3 or parts[1] not in {"agents", "skills"}:
        raise ValueError("非法的覆盖安全副本")
    kind = parts[1]
    rel = Path(*parts[2:])
    target = opencode.config_dir() / kind / rel
    if target.resolve() in _overlay_targets(opencode):
        raise ValueError("该文件当前由活动项目 overlay 管理，请先切换项目或切回全局")
    target.parent.mkdir(parents=True, exist_ok=True)
    if candidate.is_dir():
        if target.exists():
            if target.is_dir():
                shutil.rmtree(target, ignore_errors=True)
            else:
                target.unlink()
        shutil.copytree(candidate, target)
    else:
        if target.is_dir():
            shutil.rmtree(target, ignore_errors=True)
        shutil.copy2(candidate, target)
    return {
        "ok": True,
        "restored": str(target),
        "reload": opencode.reload(),
    }


@router.post("/{backup_id}/rollback")
def rollback(
    backup_id: str,
    backups: BackupStore = Depends(get_backups),
    opencode: OpenCodeService = Depends(get_opencode),
    settings: Settings = Depends(get_settings),
    prompts: PromptStore = Depends(get_prompts),
) -> dict[str, Any]:
    entry = backups.get(backup_id)
    result = backups.rollback(backup_id)
    reconciled = _reconcile_commands(
        opencode,
        settings,
        prompts,
        entry,
        [str(path) for path in result.get("restored") or []],
    )
    if reconciled:
        result["prompt"] = reconciled
    active = settings.active_project_id
    needs_overlay = any(
        _project_scope_path(settings, path) for path in result.get("restored") or []
    )
    try:
        if active and needs_overlay:
            reload_result = opencode.activate_project(active, adopt=False)
        else:
            reload_result = opencode.reload()
    except Exception as exc:  # noqa: BLE001 - files are already restored
        reload_result = {"ok": False, "output": str(exc)}
    result["reload"] = reload_result
    return result
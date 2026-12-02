"""Preview and apply one-way imports from a project directory into AgentBoard.

The project directory is only a *source* for an explicit import. AgentBoard's
``projects/<id>/`` copy stays authoritative between imports, so nothing in this
module runs automatically on application startup once the store has content.
"""

from __future__ import annotations

import hashlib
import shutil
from pathlib import Path
from typing import Any

KINDS = ("agents", "skills", "commands")


def _hash_path(path: Path) -> str:
    digest = hashlib.sha256()
    if path.is_dir():
        for item in sorted(path.rglob("*")):
            if not item.is_file():
                continue
            digest.update(item.relative_to(path).as_posix().encode("utf-8"))
            digest.update(b"\0")
            with item.open("rb") as handle:
                for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                    digest.update(chunk)
            digest.update(b"\0")
    else:
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
    return digest.hexdigest()


def _project_sources(project_path: Path) -> dict[str, dict[str, Path]]:
    """Return ``kind -> relative name -> file or skill directory``."""

    result: dict[str, dict[str, Path]] = {kind: {} for kind in KINDS}
    base = Path(project_path)
    if not base.is_dir():
        return result

    agent_root = base / ".opencode" / "agents"
    if agent_root.is_dir():
        for source in sorted(agent_root.rglob("*.md")):
            result["agents"][source.relative_to(agent_root).as_posix()] = source

    for skills_root in (base / "skills", base / ".opencode" / "skills"):
        if not skills_root.is_dir():
            continue
        for skill_md in sorted(skills_root.rglob("SKILL.md")):
            rel = skill_md.parent.relative_to(skills_root).as_posix()
            result["skills"][rel] = skill_md.parent

    for commands_root in (base / ".opencode" / "commands", base / "commands"):
        if not commands_root.is_dir():
            continue
        for source in sorted(commands_root.rglob("*.md")):
            result["commands"][source.relative_to(commands_root).as_posix()] = source

    return result


def _store_sources(store_root: Path) -> dict[str, dict[str, Path]]:
    result: dict[str, dict[str, Path]] = {kind: {} for kind in KINDS}
    for kind, pattern in (("agents", "*.md"), ("commands", "*.md"), ("skills", "SKILL.md")):
        root = Path(store_root) / kind
        if not root.is_dir():
            continue
        for item in sorted(root.rglob(pattern)):
            rel = (
                item.parent.relative_to(root).as_posix()
                if kind == "skills"
                else item.relative_to(root).as_posix()
            )
            result[kind][rel] = item.parent if kind == "skills" else item
    return result


def _status(source: Path, target: Path, source_hash: str | None = None) -> str:
    if not target.exists():
        return "new"
    source_hash = source_hash or _hash_path(source)
    return "modified" if source_hash != _hash_path(target) else "same"


def preview_project_sync(project_path: Path, store_root: Path) -> dict[str, Any]:
    sources = _project_sources(Path(project_path))
    targets = _store_sources(Path(store_root))
    changes: list[dict[str, Any]] = []
    counts = {"new": 0, "modified": 0, "same": 0, "deleted": 0}
    for kind in KINDS:
        source_map = sources[kind]
        target_map = targets[kind]
        for name, source in source_map.items():
            target = target_map.get(name)
            status = _status(source, target) if target else "new"
            counts[status] += 1
            changes.append(
                {
                    "kind": kind,
                    "name": name,
                    "status": status,
                    "source": str(source),
                    "target": str(target) if target else str(Path(store_root) / kind / name),
                }
            )
        for name, target in target_map.items():
            if name in source_map:
                continue
            counts["deleted"] += 1
            changes.append(
                {
                    "kind": kind,
                    "name": name,
                    "status": "deleted",
                    "source": "",
                    "target": str(target),
                }
            )
    changes.sort(key=lambda item: (item["kind"], item["name"]))
    return {
        "counts": counts,
        "changes": changes,
        "total": len(changes),
        "hasChanges": any(item["status"] != "same" for item in changes),
    }


def _copy_path(source: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.is_dir():
        shutil.rmtree(target, ignore_errors=True)
    elif target.exists():
        target.unlink()
    if source.is_dir():
        shutil.copytree(source, target)
    else:
        shutil.copy2(source, target)


def _backup_path(backup: Path, target: Path) -> None:
    if not target.exists():
        return
    backup.parent.mkdir(parents=True, exist_ok=True)
    if backup.exists():
        if backup.is_dir():
            shutil.rmtree(backup, ignore_errors=True)
        else:
            backup.unlink()
    if target.is_dir():
        shutil.copytree(target, backup)
    else:
        shutil.copy2(target, backup)


def apply_project_sync(
    project_path: Path,
    store_root: Path,
    backup_root: Path,
    *,
    overwrite: bool = True,
    prune: bool = False,
) -> dict[str, Any]:
    preview = preview_project_sync(project_path, store_root)
    counts = {"new": 0, "modified": 0, "deleted": 0, "skipped": 0}
    applied: list[dict[str, Any]] = []
    restore_files: list[dict[str, Any]] = []
    for change in preview["changes"]:
        kind = change["kind"]
        name = change["name"]
        status = change["status"]
        target = Path(change["target"])
        source = Path(change["source"]) if change["source"] else None
        if status == "same":
            counts["skipped"] += 1
            continue
        if status == "modified" and not overwrite:
            counts["skipped"] += 1
            continue
        if status == "deleted":
            if not prune:
                counts["skipped"] += 1
                continue
            backup = backup_root / "previous" / kind / name
            _backup_path(backup, target)
            restore_files.append(
                {"path": str(target), "existed": True, "snapshot": str(backup)}
            )
            if target.is_dir():
                shutil.rmtree(target, ignore_errors=True)
            elif target.exists():
                target.unlink()
            counts["deleted"] += 1
            applied.append(change)
            continue
        if source is None:
            continue
        backup_source = backup_root / kind / name
        _backup_path(backup_source, source)
        target_existed = target.exists()
        if target_existed:
            _backup_path(backup_root / "previous" / kind / name, target)
        restore_files.append(
            {
                "path": str(target),
                "existed": target_existed,
                "snapshot": (
                    str(backup_root / "previous" / kind / name)
                    if target_existed
                    else None
                ),
            }
        )
        _copy_path(source, target)
        counts["new" if status == "new" else "modified"] += 1
        applied.append(change)
    return {
        "counts": counts,
        "changes": applied,
        "restoreFiles": restore_files,
        "preview": preview_project_sync(project_path, store_root),
        "backupDir": str(backup_root),
    }
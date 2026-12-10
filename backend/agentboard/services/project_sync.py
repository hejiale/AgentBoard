"""Preview and apply one-way imports from a project directory into AgentBoard.

The project directory is only a *source* for an explicit import. AgentBoard's
``projects/<id>/`` copy stays authoritative between imports, so nothing in this
module runs automatically on application startup once the store has content.

Agent and Skill files are compared by their frontmatter ``description`` instead
of their body.  A broken Windows file stream makes the body read as garbage,
while the description at the head of the file usually stays readable.  When the
description changes we update the AgentBoard copy immediately and hand the body
off to AI regeneration; when even the description is unreadable the entry is
left untouched and reported instead of copying garbage over a good copy.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import time
from pathlib import Path
from typing import Any

from agentboard.services.agent_skills import parse_skills_block
from agentboard.services.frontmatter import dump_agent_markdown, split_frontmatter
from agentboard.services.skills import (
    description_zh_of,
    read_skill_text,
    write_skill_markdown,
)
from agentboard.services.text_clean import looks_corrupted

KINDS = ("agents", "skills", "commands")
DESCRIPTION_KINDS = ("agents", "skills")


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


def _document_file(path: Path, kind: str) -> Path:
    return path / "SKILL.md" if kind == "skills" else path


def _read_document(path: Path) -> dict[str, Any]:
    """Read frontmatter/body and flag a stream that decodes to garbage."""

    text = read_skill_text(path)
    meta, body, had_frontmatter = split_frontmatter(text)
    description = " ".join(str(meta.get("description") or "").split()).strip()
    description_zh = " ".join(description_zh_of(meta).split()).strip()
    corrupted = looks_corrupted(text)
    description_corrupted = (
        "\ufffd" in description
        or "\ufffd" in description_zh
        or looks_corrupted(description, min_length=1)
        or looks_corrupted(description_zh, min_length=1)
    )
    return {
        "meta": meta if isinstance(meta, dict) else {},
        "body": body,
        "hadFrontmatter": had_frontmatter,
        "corrupted": corrupted,
        "description": description,
        "descriptionZh": description_zh,
        "descriptionCorrupted": description_corrupted,
        "readable": bool(description or description_zh) and not description_corrupted,
    }


def _description_matches(
    source_doc: dict[str, Any], target_doc: dict[str, Any]
) -> bool:
    pairs = [
        (key, str(source_doc.get(key) or "").strip())
        for key in ("description", "descriptionZh")
        if str(source_doc.get(key) or "").strip()
    ]
    if not pairs:
        return False
    return all(
        value == str(target_doc.get(key) or "").strip() for key, value in pairs
    )


def _description_status(kind: str, source: Path, target: Path) -> str:
    try:
        source_doc = _read_document(_document_file(source, kind))
    except OSError:
        return "unreadable"
    if not source_doc["readable"]:
        if source_doc["descriptionCorrupted"] or source_doc["corrupted"]:
            return "unreadable"
        # No description at all: fall back to a normal file copy.
        return "modified"
    try:
        target_doc = _read_document(_document_file(target, kind))
    except OSError:
        return "modified"
    if (
        target_doc["readable"]
        and not target_doc["corrupted"]
        and _description_matches(source_doc, target_doc)
    ):
        return "same"
    return "modified"


def _safe_meta(meta: dict[str, Any]) -> dict[str, Any]:
    try:
        return json.loads(json.dumps(meta, ensure_ascii=False, default=str))
    except (TypeError, ValueError):
        return dict(meta)


def _placeholder_body(kind: str) -> str:
    if kind == "agents":
        return "<!-- AgentBoard: 项目描述已更新，正文正在由 AI 重新生成。 -->"
    return "## 正在生成\n\nAgentBoard 正在根据最新描述重新生成正文…"


def _plan_description_sync(
    kind: str,
    source: Path,
    target: Path,
) -> dict[str, Any]:
    """Decide whether a project Agent/Skill should update AgentBoard.

    Returns ``{"skip": True, "reason": ...}`` when the description is unreadable
    or unchanged, otherwise the metadata and body to keep until AI finishes.
    """

    source_file = _document_file(source, kind)
    source_doc = _read_document(source_file)
    if not source_doc["readable"]:
        return {
            "skip": True,
            "reason": "description-unreadable",
            "source": str(source_file),
            "sourceCorrupted": source_doc["corrupted"],
            "descriptionCorrupted": source_doc["descriptionCorrupted"],
            "meta": _safe_meta(source_doc["meta"]),
        }

    target_file = _document_file(target, kind)
    target_doc = _read_document(target_file) if target_file.is_file() else None
    if (
        target_doc is not None
        and target_doc["readable"]
        and not target_doc["corrupted"]
        and _description_matches(source_doc, target_doc)
    ):
        return {
            "skip": True,
            "reason": "description-unchanged",
            "source": str(source_file),
            "sourceCorrupted": source_doc["corrupted"],
            "meta": _safe_meta(source_doc["meta"]),
        }

    body = ""
    if target_doc is not None and not target_doc["corrupted"]:
        body = target_doc["body"]
    elif not source_doc["corrupted"]:
        body = source_doc["body"]
    if not body.strip() and not source_doc["corrupted"]:
        body = source_doc["body"]

    refs: list[dict[str, Any]] = []
    if kind == "agents":
        refs, _ = parse_skills_block(body)

    return {
        "skip": False,
        "source": str(source_file),
        "sourceCorrupted": source_doc["corrupted"],
        "description": source_doc["description"] or source_doc["descriptionZh"],
        "descriptionZh": source_doc["descriptionZh"],
        "meta": _safe_meta(source_doc["meta"]),
        "body": body,
        "refs": refs,
    }


def preview_project_sync(project_path: Path, store_root: Path) -> dict[str, Any]:
    sources = _project_sources(Path(project_path))
    targets = _store_sources(Path(store_root))
    changes: list[dict[str, Any]] = []
    counts = {"new": 0, "modified": 0, "same": 0, "deleted": 0, "unreadable": 0}
    for kind in KINDS:
        source_map = sources[kind]
        target_map = targets[kind]
        for name, source in source_map.items():
            target = target_map.get(name)
            if target is None:
                status = "new"
            elif kind in DESCRIPTION_KINDS:
                status = _description_status(kind, source, target)
            else:
                status = _status(source, target)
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
        "hasChanges": any(
            item["status"] in {"new", "modified", "deleted"} for item in changes
        ),
    }


def _unlink_with_retry(path: Path) -> None:
    """Windows can briefly keep a just-read file locked (AV / indexer)."""

    for attempt in range(6):
        try:
            path.unlink()
            return
        except FileNotFoundError:
            return
        except PermissionError:
            if attempt == 5:
                raise
            time.sleep(0.05 * (attempt + 1))


def _replace_with_retry(source: Path, target: Path) -> None:
    for attempt in range(6):
        try:
            os.replace(source, target)
            return
        except PermissionError:
            if attempt == 5:
                raise
            time.sleep(0.05 * (attempt + 1))


def _copy_path(source: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.is_dir():
        shutil.rmtree(target, ignore_errors=True)
    elif target.exists():
        _unlink_with_retry(target)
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
            _unlink_with_retry(backup)
    if target.is_dir():
        shutil.copytree(target, backup)
    else:
        shutil.copy2(target, backup)


def _record_restore(
    target: Path, target_existed: bool, backup_root: Path, kind: str, name: str
) -> dict[str, Any]:
    return {
        "path": str(target),
        "existed": target_existed,
        "snapshot": (
            str(backup_root / "previous" / kind / name) if target_existed else None
        ),
    }


def _write_agent_document(
    target: Path,
    plan: dict[str, Any],
    *,
    fallback_body: str = "",
) -> str:
    meta = dict(plan.get("meta") or {})
    description = str(plan.get("description") or "").strip()
    description_zh = str(plan.get("descriptionZh") or "").strip()
    if description:
        meta["description"] = description
    if description_zh:
        meta["description_zh"] = description_zh
    body = str(plan.get("body") or "").strip() or fallback_body
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + ".agentboard.tmp")
    tmp.write_text(dump_agent_markdown(meta, body), encoding="utf-8", newline="\n")
    _replace_with_retry(tmp, target)
    return body


def _write_skill_document(
    target_dir: Path,
    plan: dict[str, Any],
    *,
    fallback_body: str = "",
) -> str:
    meta = dict(plan.get("meta") or {})
    description = str(plan.get("description") or "").strip()
    description_zh = str(plan.get("descriptionZh") or "").strip()
    if description:
        meta["description"] = description
    elif description_zh:
        meta["description"] = description_zh
    if description_zh:
        meta["description_zh"] = description_zh
    body = str(plan.get("body") or "").strip() or fallback_body
    target_dir.mkdir(parents=True, exist_ok=True)
    write_skill_markdown(target_dir / "SKILL.md", meta, body)
    return body


def apply_project_sync(
    project_path: Path,
    store_root: Path,
    backup_root: Path,
    *,
    overwrite: bool = True,
    prune: bool = False,
    regenerate_new: bool = True,
) -> dict[str, Any]:
    preview = preview_project_sync(project_path, store_root)
    counts = {"new": 0, "modified": 0, "deleted": 0, "skipped": 0}
    applied: list[dict[str, Any]] = []
    restore_files: list[dict[str, Any]] = []
    pending_generations: list[dict[str, Any]] = []
    skipped_descriptions: list[dict[str, Any]] = []
    for change in preview["changes"]:
        kind = change["kind"]
        name = change["name"]
        status = change["status"]
        target = Path(change["target"])
        source = Path(change["source"]) if change["source"] else None
        if status in {"same", "unreadable"}:
            counts["skipped"] += 1
            if status == "unreadable":
                skipped_descriptions.append(
                    {
                        "kind": kind,
                        "name": name,
                        "path": change["source"],
                        "reason": "描述乱码或缺失，已跳过",
                    }
                )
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
                _unlink_with_retry(target)
            counts["deleted"] += 1
            applied.append(change)
            continue
        if source is None:
            continue

        if kind in DESCRIPTION_KINDS:
            plan = _plan_description_sync(kind, source, target)
            if plan["skip"]:
                missing_description = (
                    plan["reason"] == "description-unreadable"
                    and not plan.get("sourceCorrupted")
                    and not plan.get("descriptionCorrupted")
                )
                if not missing_description:
                    counts["skipped"] += 1
                    if plan["reason"] == "description-unreadable":
                        skipped_descriptions.append(
                            {
                                "kind": kind,
                                "name": name,
                                "path": plan.get("source", change["source"]),
                                "reason": "描述乱码或缺失，已跳过",
                            }
                        )
                    continue
            if plan["skip"] or (
                status == "new"
                and not regenerate_new
                and not plan.get("sourceCorrupted")
            ):
                # First-time adoption of a clean file, or a file without a
                # description: keep the original body instead of spending an
                # AI call for every project asset.
                pass
            else:
                _backup_path(backup_root / kind / name, source)
                target_existed = target.exists()
                if target_existed:
                    _backup_path(backup_root / "previous" / kind / name, target)
                restore_files.append(
                    _record_restore(target, target_existed, backup_root, kind, name)
                )
                if kind == "skills":
                    _copy_path(source, target)
                    _write_skill_document(
                        target,
                        plan,
                        fallback_body=_placeholder_body(kind),
                    )
                else:
                    _write_agent_document(
                        target,
                        plan,
                        fallback_body=_placeholder_body(kind),
                    )
                counts["new" if status == "new" else "modified"] += 1
                applied.append(change)
                pending_generations.append(
                    {
                        "kind": kind,
                        "name": name,
                        "target": str(_document_file(target, kind)),
                        "source": plan.get("source", change["source"]),
                        "description": plan.get("description") or "",
                        "descriptionZh": plan.get("descriptionZh") or "",
                        "meta": plan.get("meta") or {},
                        "body": plan.get("body") or "",
                        "skills": plan.get("refs") or [],
                    }
                )
                continue

        backup_source = backup_root / kind / name
        _backup_path(backup_source, source)
        target_existed = target.exists()
        if target_existed:
            _backup_path(backup_root / "previous" / kind / name, target)
        restore_files.append(
            _record_restore(target, target_existed, backup_root, kind, name)
        )
        _copy_path(source, target)
        counts["new" if status == "new" else "modified"] += 1
        applied.append(change)
    return {
        "counts": counts,
        "changes": applied,
        "restoreFiles": restore_files,
        "pendingGenerations": pending_generations,
        "skippedDescriptions": skipped_descriptions,
        "preview": preview_project_sync(project_path, store_root),
        "backupDir": str(backup_root),
    }

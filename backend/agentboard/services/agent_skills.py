"""Helpers for linking OpenCode agents to skills.

OpenCode derives a skill's runtime ID from its path, so the last directory
segment is what belongs in ``permissions`` and in the agent prompt.  AgentBoard
keeps the human-readable skill list inside a marked Markdown block; the JSON
comment makes the block round-trippable without adding non-OpenCode frontmatter.
"""

from __future__ import annotations

import fnmatch
import json
import re
from typing import Any

SKILLS_BLOCK_RE = re.compile(
    r"<!--\s*agentboard:skills:start\s*(?P<data>\{.*?\})\s*-->\s*"
    r".*?<!--\s*agentboard:skills:end\s*-->",
    re.DOTALL,
)
SKILL_REL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,500}$")


def runtime_skill_id(dir_name: str) -> str:
    """Return the ID OpenCode uses for a skill directory.

    ``<source>/teams/release/SKILL.md`` is exposed as ``release``, not
    ``teams/release``.
    """

    normalized = str(dir_name or "").replace("\\", "/").strip("/")
    return normalized.rsplit("/", 1)[-1] if normalized else ""


def normalize_ref(ref: dict[str, Any]) -> dict[str, Any] | None:
    """Validate and canonicalise a stored skill reference."""

    if not isinstance(ref, dict):
        return None
    scope = str(ref.get("scope") or "global").strip().lower()
    if scope not in {"global", "project"}:
        return None
    project_id = str(ref.get("projectId") or "").strip() or None
    if scope == "global":
        project_id = None
    elif not project_id:
        return None

    raw = str(ref.get("dir") or "").replace("\\", "/").strip()
    if not raw or raw.startswith("/") or re.match(r"^[A-Za-z]:", raw):
        return None
    dir_name = raw.strip("/")
    parts = dir_name.split("/")
    if any(part in {"", ".", ".."} for part in parts):
        return None
    if not SKILL_REL_RE.match(dir_name):
        return None
    return {"scope": scope, "projectId": project_id, "dir": dir_name}


def normalize_refs(items: Any) -> list[dict[str, Any]]:
    if not isinstance(items, list):
        return []
    result: list[dict[str, Any]] = []
    seen: set[tuple[str, str | None, str]] = set()
    for item in items:
        if not isinstance(item, dict):
            continue
        ref = normalize_ref(item)
        if ref is None:
            continue
        key = (ref["scope"], ref["projectId"], ref["dir"])
        if key in seen:
            continue
        seen.add(key)
        result.append(ref)
    return result


def _one_line(value: Any, limit: int = 240) -> str:
    text = " ".join(str(value or "").split())
    if len(text) > limit:
        return text[:limit].rstrip() + "…"
    return text


def render_skills_block(items: Any) -> str:
    """Render the managed skill section, or an empty string when unlinked."""

    resolved: list[dict[str, Any]] = []
    seen: set[tuple[str, str | None, str]] = set()
    for item in items or []:
        if not isinstance(item, dict):
            continue
        ref = normalize_ref(item)
        if ref is None:
            continue
        key = (ref["scope"], ref["projectId"], ref["dir"])
        if key in seen:
            continue
        seen.add(key)
        resolved.append(
            {
                **ref,
                "name": item.get("name"),
                "description": item.get("description"),
                "descriptionZh": item.get("descriptionZh"),
                "projectName": item.get("projectName"),
            }
        )

    if not resolved:
        return ""

    payload = {
        "items": [
            {"scope": item["scope"], "projectId": item["projectId"], "dir": item["dir"]}
            for item in resolved
        ]
    }
    lines = [
        "<!-- agentboard:skills:start",
        json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
        "-->",
        "## 可用 Skills",
        "",
    ]
    for item in resolved:
        runtime_id = runtime_skill_id(item["dir"])
        name = _one_line(item.get("name"), 80)
        description = _one_line(
            item.get("descriptionZh") or item.get("description") or "", 240
        )
        if item["scope"] == "project":
            project_name = _one_line(item.get("projectName") or item.get("projectId"), 80)
            scope_label = f"项目级 · {project_name}" if project_name else "项目级"
        else:
            scope_label = "全局"
        label = f"`{runtime_id}`（{scope_label}"
        if name and name != runtime_id:
            label += f" · {name}"
        label += "）"
        lines.append(f"- {label}" + (f" — {description}" if description else ""))
    lines.extend(
        [
            "",
            "> 需要时使用 `skill` 工具按精确 ID 加载；不要调用未列出的 Skill。",
            "<!-- agentboard:skills:end -->",
        ]
    )
    return "\n".join(lines)


def parse_skills_block(body: str) -> tuple[list[dict[str, Any]], str]:
    """Return ``(refs, body_without_managed_block)``.

    Invalid JSON leaves the body untouched so a broken block is never silently
    destroyed; individual invalid refs inside otherwise valid JSON are ignored.
    """

    text = body or ""
    match = SKILLS_BLOCK_RE.search(text)
    if match is None:
        return [], text
    try:
        data = json.loads(match.group("data"))
    except json.JSONDecodeError:
        return [], text
    items = normalize_refs(data.get("items") if isinstance(data, dict) else None)
    return items, SKILLS_BLOCK_RE.sub("", text).strip()


def append_skills_block(body: str, items: Any) -> str:
    clean = SKILLS_BLOCK_RE.sub("", body or "").strip()
    block = render_skills_block(items)
    if not block:
        return clean
    return f"{clean}\n\n{block}".strip()


def _is_skill_allow(rule: dict[str, Any]) -> bool:
    resource = str(rule.get("resource") or "").strip()
    return (
        str(rule.get("action") or "").strip().lower() == "skill"
        and str(rule.get("effect") or "allow").strip().lower() == "allow"
        and resource not in {"", "*"}
    )


def merge_skill_permissions(
    permissions: list[dict[str, Any]] | None,
    old_items: Any,
    new_items: Any,
) -> list[dict[str, Any]]:
    """Add exact skill allows and remove ones owned by unlinked skills.

    Only exact ``action=skill / effect=allow`` rules are managed.  Wildcards,
    ``ask`` / ``deny`` rules and permissions for unrelated skills are preserved.
    """

    old_ids = {runtime_skill_id(item["dir"]) for item in normalize_refs(old_items)}
    new_ids = {runtime_skill_id(item["dir"]) for item in normalize_refs(new_items)}
    remove = old_ids - new_ids

    result: list[dict[str, Any]] = []
    seen: set[str] = set()
    for rule in permissions or []:
        if not isinstance(rule, dict):
            continue
        if _is_skill_allow(rule):
            resource = str(rule.get("resource") or "").strip()
            if resource in remove:
                continue
            if resource in new_ids:
                if resource in seen:
                    continue
                seen.add(resource)
        result.append(dict(rule))

    for runtime_id in sorted(new_ids):
        if runtime_id in seen:
            continue
        result.append({"action": "skill", "resource": runtime_id, "effect": "allow"})
        seen.add(runtime_id)
    return result


def skill_permission_effect(
    permissions: list[dict[str, Any]] | None, runtime_id: str
) -> str | None:
    """Return the last matching effect for a skill, or ``None`` if no rule matches."""

    effect: str | None = None
    for rule in permissions or []:
        if not isinstance(rule, dict):
            continue
        action = str(rule.get("action") or "").strip().lower()
        if action not in {"skill", "*"}:
            continue
        resource = str(rule.get("resource") or "*")
        if fnmatch.fnmatchcase(runtime_id, resource):
            effect = str(rule.get("effect") or "allow").strip().lower()
    return effect
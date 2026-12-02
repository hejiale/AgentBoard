"""Minimal, lossless-enough YAML frontmatter handling for OpenCode Markdown files."""

from __future__ import annotations

import json
from typing import Any

import yaml

from agentboard.services.text_clean import strip_control_chars

FIELD_ORDER = ("description", "mode", "model", "color", "steps", "hidden", "permissions")


def split_frontmatter(text: str) -> tuple[dict[str, Any], str, bool]:
    """Return ``(frontmatter, body, had_frontmatter)`` without modifying the body."""
    text = text.lstrip("\ufeff")
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}, text, False

    closing = None
    for index in range(1, len(lines)):
        if lines[index].strip() == "---":
            closing = index
            break
    if closing is None:
        return {}, text, False

    raw = "\n".join(lines[1:closing])
    try:
        meta = yaml.safe_load(raw) or {}
    except yaml.YAMLError:
        meta = {}
    if not isinstance(meta, dict):
        meta = {}
    body = "\n".join(lines[closing + 1 :])
    return meta, body.lstrip("\n"), True


def _scalar(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    return json.dumps(str(value), ensure_ascii=False)


def dump_agent_markdown(meta: dict[str, Any], body: str) -> str:
    lines = ["---"]
    for key in FIELD_ORDER:
        value = meta.get(key)
        if key == "permissions":
            rules = value or []
            if rules:
                lines.append("permissions:")
                for rule in rules:
                    lines.append(f"  - action: {_scalar(rule.get('action', '*'))}")
                    lines.append(f"    resource: {_scalar(rule.get('resource', '*'))}")
                    lines.append(f"    effect: {rule.get('effect', 'allow')}")
            continue
        if key == "hidden":
            if value:
                lines.append("hidden: true")
            continue
        if value is None or value == "":
            continue
        lines.append(f"{key}: {_scalar(value)}")
    lines.append("---")
    lines.append("")
    return "\n".join(lines) + strip_control_chars(body).strip() + "\n"


def agent_meta(payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "description": payload.get("description") or "",
        "mode": payload.get("mode") or "primary",
        "model": payload.get("model") or None,
        "color": payload.get("color") or None,
        "steps": payload.get("steps"),
        "hidden": bool(payload.get("hidden")),
        "permissions": payload.get("permissions") or [],
    }
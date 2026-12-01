"""Test-case step DSL helpers.

The first version intentionally supports a small, auditable language instead of
running arbitrary Playwright code from the UI.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

ALLOWED_ACTIONS = {
    "assert",
    "click",
    "fill",
    "goto",
    "press",
    "screenshot",
    "wait",
}

MAX_STEPS = 100
NUMBERING_RE = re.compile(r"^\s*(?:\d+[.)、]|[-*])\s+")


def _clean_line(line: str) -> str:
    text = line.strip()
    if text.startswith("```"):
        return ""
    if text.startswith("`") and text.endswith("`") and len(text) >= 2:
        text = text[1:-1].strip()
    if text.startswith("#"):
        return text
    return NUMBERING_RE.sub("", text).strip()


def _validate_line(line: str) -> str | None:
    if not line or line.startswith("#"):
        return None
    parts = line.split(maxsplit=2)
    action = parts[0].lower()
    rest = parts[1] if len(parts) > 1 else ""
    if action not in ALLOWED_ACTIONS:
        return f"不支持的动作：{action}"
    if action == "wait" and (not rest.isdigit() or int(rest) < 0):
        return "wait 需要毫秒数，例如 wait 1000"
    if action == "click" and not (
        rest.startswith("text=") or rest.startswith("css=")
    ):
        return "click 需要 text= 或 css= 选择器"
    if action == "fill":
        if len(parts) < 3 or not (
            parts[1].startswith("text=") or parts[1].startswith("css=")
        ):
            return "fill 格式：fill css=#input 值"
    if action == "press" and not rest:
        return "press 需要按键名，例如 press Enter"
    if action == "goto" and not rest:
        return "goto 需要地址或路径"
    if action == "assert":
        if not (
            rest.startswith("text=")
            or rest == "no-api-error"
            or rest == "no-console-error"
        ):
            return "assert 支持 text=、no-api-error、no-console-error"
    if action == "screenshot" and rest:
        return "screenshot 不需要参数"
    return None


def normalize_steps(text: str | None, *, strict: bool = False) -> tuple[str, list[str]]:
    """Return normalized DSL and human-readable warnings.

    ``strict`` is used for AI output: unsupported lines are dropped instead of
    being persisted.  User-entered steps keep their lines so nothing disappears
    silently.
    """
    lines: list[str] = []
    warnings: list[str] = []
    for index, raw in enumerate((text or "").splitlines(), start=1):
        line = _clean_line(raw)
        if not line:
            continue
        problem = _validate_line(line)
        if problem:
            warnings.append(f"第 {index} 行：{problem}")
            if strict:
                continue
        lines.append(line)
        if len(lines) >= MAX_STEPS:
            warnings.append(f"步骤超过 {MAX_STEPS} 行，后续内容已截断")
            break
    return "\n".join(lines), warnings


def count_steps(text: str | None) -> int:
    steps, _ = normalize_steps(text)
    return sum(1 for line in steps.splitlines() if line and not line.startswith("#"))


@dataclass(frozen=True)
class Step:
    action: str
    raw: str
    arg: str = ""
    selector: str = ""
    value: str = ""


def parse_steps(text: str | None) -> list[Step]:
    """Turn normalized DSL lines into executable step records."""
    normalized, _ = normalize_steps(text)
    steps: list[Step] = []
    for raw in normalized.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("#"):
            steps.append(Step(action="comment", raw=line))
            continue
        parts = line.split(maxsplit=2)
        action = parts[0].lower()
        rest = parts[1] if len(parts) > 1 else ""
        if action == "fill":
            selector = parts[1] if len(parts) > 1 else ""
            value = parts[2] if len(parts) > 2 else ""
            steps.append(
                Step(
                    action=action,
                    raw=line,
                    selector=selector,
                    value=value,
                )
            )
        else:
            steps.append(Step(action=action, raw=line, arg=rest))
    return steps
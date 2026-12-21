"""Read-only guardrail catalog derived from the global ESLint guard.

规则源不在项目仓库里，而是由 AgentBoard 维护在全局 OpenCode 配置目录：
``~/.config/opencode/guardrails/agent-guard.cjs``。执行 lint 检查时由
``CheckService`` 通过 ``--config`` 叠加到项目自身的 ESLint 配置上。
"""

from __future__ import annotations

import hashlib
import os
import re
import sys
from pathlib import Path
from typing import Any

from agentboard.config import Settings
from agentboard.services.api_diagnose import resolve_project

GUARD_DIR_NAME = "guardrails"
GUARD_SOURCE_NAME = "agent-guard.cjs"
OVERLAY_CONFIG_NAME = "overlay.config.cjs"
INTEGRATION_DIR = Path("integrations") / "agent-guard"
CONFIG_NAMES = (
    "eslint.config.cjs",
    "eslint.config.js",
    "eslint.config.mjs",
    "eslint.config.ts",
    "eslint.config.mts",
    "eslint.config.cts",
)
_RULE_RE = re.compile(r"\[(API-\d+|STYLE-\d+)\]\s*([^'\"\r\n]+)")


def parse_guardrail_rules(source: str) -> list[dict[str, str]]:
    """Extract rule ids and messages from the global agent-guard source."""

    rules: list[dict[str, str]] = []
    seen: set[str] = set()
    for match in _RULE_RE.finditer(source or ""):
        rule_id = match.group(1)
        if rule_id in seen:
            continue
        seen.add(rule_id)
        title = match.group(2).strip().rstrip("。.;； ").strip()
        if not title:
            title = rule_id
        rules.append(
            {
                "id": rule_id,
                "title": title,
                "enforcement": "eslint",
                "skill": "api-conventions" if rule_id.startswith("API-") else "style-guard",
            }
        )
    return rules


def _repo_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[3]


def _integration_dir() -> Path:
    return _repo_root() / INTEGRATION_DIR


def _config_dir(settings: Settings) -> Path:
    override = settings.opencode_config_override
    if override:
        return override
    xdg = os.environ.get("XDG_CONFIG_HOME")
    return Path(xdg) / "opencode" if xdg else Path.home() / ".config" / "opencode"


def global_guard_dir(settings: Settings) -> Path:
    return _config_dir(settings) / GUARD_DIR_NAME


def global_guard_path(settings: Settings) -> Path:
    return global_guard_dir(settings) / GUARD_SOURCE_NAME


def global_overlay_path(settings: Settings) -> Path:
    return global_guard_dir(settings) / OVERLAY_CONFIG_NAME


def _sync_file(source: Path, target: Path) -> bool:
    """Keep the global copy in sync with the AgentBoard integration source."""

    if not source.is_file():
        return target.is_file()
    try:
        data = source.read_bytes()
    except OSError:
        return target.is_file()
    try:
        if target.is_file() and target.read_bytes() == data:
            return True
        target.parent.mkdir(parents=True, exist_ok=True)
        temp = target.with_suffix(target.suffix + ".tmp")
        temp.write_bytes(data)
        os.replace(temp, target)
        return True
    except OSError:
        return target.is_file()


def ensure_global_guard(settings: Settings) -> Path:
    """Copy the guard source and overlay wrapper into the global config dir."""

    source_dir = _integration_dir()
    target_dir = global_guard_dir(settings)
    _sync_file(source_dir / GUARD_SOURCE_NAME, target_dir / GUARD_SOURCE_NAME)
    _sync_file(source_dir / OVERLAY_CONFIG_NAME, target_dir / OVERLAY_CONFIG_NAME)
    return target_dir / GUARD_SOURCE_NAME


def guard_runtime(settings: Settings) -> dict[str, str] | None:
    """Return global guard file paths when the rule source is usable."""

    guard_path = ensure_global_guard(settings)
    overlay_path = guard_path.with_name(OVERLAY_CONFIG_NAME)
    if not guard_path.is_file() or not overlay_path.is_file():
        return None
    try:
        source_text = guard_path.read_text(encoding="utf-8-sig", errors="replace")
    except OSError:
        return None
    if not parse_guardrail_rules(source_text):
        return None
    return {"source": str(guard_path), "overlay": str(overlay_path)}


def _covered_apps(root: Path) -> list[str]:
    """Apps whose lint check automatically receives the global guard overlay."""

    apps: list[str] = []
    apps_dir = root / "apps"
    if not apps_dir.is_dir():
        return apps
    for app_dir in sorted(path for path in apps_dir.iterdir() if path.is_dir()):
        if not (app_dir / "src").is_dir():
            continue
        if any((app_dir / config_name).is_file() for config_name in CONFIG_NAMES):
            apps.append(app_dir.name)
    return apps


def _display_path(path: Path) -> str:
    try:
        home = Path.home().resolve()
        resolved = path.resolve()
        relative = resolved.relative_to(home)
    except (OSError, ValueError):
        return path.as_posix()
    return "~/" + relative.as_posix()


def catalog(settings: Settings, project_id: str | None = None) -> dict[str, Any]:
    project = resolve_project(settings, project_id)
    root = Path(project["path"])
    guard_path = ensure_global_guard(settings)
    source_exists = guard_path.is_file()
    source_hash = ""
    source_text = ""
    if source_exists:
        try:
            raw = guard_path.read_bytes()
            source_hash = hashlib.sha256(raw).hexdigest()[:16]
            source_text = raw.decode("utf-8-sig", errors="replace")
        except OSError:
            source_text = ""

    parsed = parse_guardrail_rules(source_text) if source_exists else []
    covered_apps = _covered_apps(root)
    enforced = bool(source_exists and parsed)
    rules = [
        {
            **rule,
            "enforced": enforced,
            "enabledApps": covered_apps,
        }
        for rule in parsed
    ]
    if not source_exists:
        verification = "source-missing"
    elif not rules:
        verification = "no-rules"
    else:
        verification = "global-enforced"

    return {
        "projectId": project["id"],
        "projectName": project.get("name") or "",
        "source": _display_path(guard_path),
        "sourceExists": source_exists,
        "sourceHash": source_hash,
        "verified": verification == "global-enforced",
        "verification": verification,
        "enabledApps": covered_apps,
        "rules": rules,
        "count": len(rules),
        "note": (
            "规则源位于全局配置目录，由 AgentBoard 在执行 lint 时通过 ESLint --config "
            "叠加到项目，无需改动项目仓库；实际 lint 结果仍以 checks_run 为准。"
        ),
    }

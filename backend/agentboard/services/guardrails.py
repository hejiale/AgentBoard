"""Read-only guardrail catalog derived from the project's real ESLint guard."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Any

from agentboard.config import Settings
from agentboard.services.api_diagnose import resolve_project

GUARD_SOURCE = Path("packages") / "eslint-config" / "agent-guard.cjs"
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
    """Extract rule ids and messages from the real agent-guard source."""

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


def _enabled_apps(root: Path) -> list[str]:
    enabled: list[str] = []
    apps_dir = root / "apps"
    if not apps_dir.is_dir():
        return enabled
    for app_dir in sorted(path for path in apps_dir.iterdir() if path.is_dir()):
        if not (app_dir / "src").is_dir():
            continue
        for config_name in CONFIG_NAMES:
            config_path = app_dir / config_name
            if not config_path.is_file():
                continue
            try:
                text = config_path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            if "agent-guard" in text or "withAgentGuard" in text:
                enabled.append(app_dir.name)
            break
    return enabled


def catalog(settings: Settings, project_id: str | None = None) -> dict[str, Any]:
    project = resolve_project(settings, project_id)
    root = Path(project["path"])
    guard_path = root / GUARD_SOURCE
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
    enabled_apps = _enabled_apps(root)
    rules = [
        {
            **rule,
            "enforced": bool(enabled_apps),
            "enabledApps": enabled_apps,
        }
        for rule in parsed
    ]
    if not source_exists:
        verification = "source-missing"
    elif not rules:
        verification = "no-rules"
    elif not enabled_apps:
        verification = "source-parsed-no-apps"
    else:
        verification = "enforced-in-apps"

    return {
        "projectId": project["id"],
        "projectName": project.get("name") or "",
        "source": GUARD_SOURCE.as_posix(),
        "sourceExists": source_exists,
        "sourceHash": source_hash,
        "verified": verification == "enforced-in-apps",
        "verification": verification,
        "enabledApps": enabled_apps,
        "rules": rules,
        "count": len(rules),
        "note": (
            "规则由 agent-guard.cjs 源码静态解析；enforced 表示检测到应用配置引用 "
            "agent-guard。实际 lint 结果仍以 checks_run 为准。"
        ),
    }

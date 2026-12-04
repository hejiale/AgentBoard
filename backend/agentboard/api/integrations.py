"""OpenCode MCP / plugin integration status."""

from __future__ import annotations

import shutil
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends

from agentboard.api.deps import get_opencode, get_settings
from agentboard.config import Settings
from agentboard.schemas import McpInstallPayload
from agentboard.services.opencode import OpenCodeService, run_cli

router = APIRouter(prefix="/integrations", tags=["integrations"])

MCP_SCRIPTS = {
    "ab-kb": "agentboard-mcp.cmd",
    "ab-test": "agentboard-test-mcp.cmd",
    "ab-impact": "agentboard-impact-mcp.cmd",
    "ab-checks": "agentboard-checks-mcp.cmd",
    "ab-browser": "agentboard-browser-mcp.cmd",
}


def _mcp_home_args(
    settings: Settings, *, as_text: bool = False
) -> list[str] | str:
    """Only pin AGENTBOARD_HOME when the user pinned it themselves.

    Default/launcher-based data dirs are resolved by the CLI at process start,
    so MCP servers keep following the data dir chosen in the settings page.
    """
    if settings.home_source not in {"env", "explicit"}:
        return "" if as_text else []
    if as_text:
        return f'--env "AGENTBOARD_HOME={settings.home}" '
    return ["--env", f"AGENTBOARD_HOME={settings.home}"]


def _repo_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[3]


def _plugin_configured(config_dir: Path) -> bool:
    for name in ("opencode.jsonc", "opencode.json"):
        path = config_dir / name
        if not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        if "opencode-api-doctor" in text or "integrations/opencode-api-doctor" in text:
            return True
    return False


@router.get("")
def integration_status(
    settings: Settings = Depends(get_settings),
    opencode: OpenCodeService = Depends(get_opencode),
) -> dict[str, Any]:
    root = _repo_root()
    scripts = {
        name: root / "scripts" / filename for name, filename in MCP_SCRIPTS.items()
    }
    plugin_dir = root / "integrations" / "opencode-api-doctor"
    config_dir = opencode.config_dir()
    return {
        "dataDir": str(settings.home),
        "configDir": str(config_dir),
        "repoRoot": str(root),
        "mcp": opencode.mcp_list(),
        "plugin": {
            "path": str(plugin_dir),
            "exists": plugin_dir.is_dir(),
            "configured": _plugin_configured(config_dir),
            "log": str(settings.logs_dir / "opencode-api-doctor.log"),
        },
        "scripts": {
            name: {"path": str(path), "exists": path.is_file()}
            for name, path in scripts.items()
        },
        "installHint": (
            "opencode mcp add ab-kb --global "
            f"{_mcp_home_args(settings, as_text=True)}-- "
            f'"{scripts["ab-kb"]}"'
        ),
    }


@router.post("/mcp/install")
def install_mcp_servers(
    payload: McpInstallPayload,
    settings: Settings = Depends(get_settings),
    opencode: OpenCodeService = Depends(get_opencode),
) -> dict[str, Any]:
    names = payload.names or list(MCP_SCRIPTS)
    current = opencode.mcp_list().get("raw", "")
    root = _repo_root()
    backup_dir = (
        settings.backups_dir
        / "integrations"
        / f"{datetime.now():%Y%m%d-%H%M%S-%f}"
    )
    for name in ("opencode.jsonc", "opencode.json"):
        path = opencode.config_dir() / name
        if path.is_file():
            backup_dir.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, backup_dir / name)
    results: list[dict[str, Any]] = []
    for name in names:
        filename = MCP_SCRIPTS.get(name)
        if filename is None:
            results.append(
                {"name": name, "ok": False, "skipped": False, "output": "未知的 MCP 服务"}
            )
            continue
        if name in current:
            results.append(
                {"name": name, "ok": True, "skipped": True, "output": "已存在，跳过"}
            )
            continue
        script = root / "scripts" / filename
        if not script.is_file():
            results.append(
                {
                    "name": name,
                    "ok": False,
                    "skipped": False,
                    "output": f"启动脚本不存在：{script}",
                }
            )
            continue
        try:
            proc = run_cli(
                [
                    "mcp",
                    "add",
                    name,
                    "--global",
                    *_mcp_home_args(settings),
                    "--",
                    str(script),
                ],
                timeout=60,
            )
            output = ((proc.stdout or "") + (proc.stderr or "")).strip()
            results.append(
                {
                    "name": name,
                    "ok": proc.returncode == 0,
                    "skipped": False,
                    "output": output,
                }
            )
        except Exception as exc:  # noqa: BLE001
            results.append(
                {"name": name, "ok": False, "skipped": False, "output": str(exc)}
            )
    return {
        "ok": all(item["ok"] for item in results),
        "results": results,
        "backupDir": str(backup_dir) if backup_dir.exists() else "",
    }
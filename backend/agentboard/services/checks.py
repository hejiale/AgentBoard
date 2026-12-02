"""Project-local check presets (lint / typecheck / build / test).

Only package.json scripts are executed. There is no arbitrary command input.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import threading
import time
from pathlib import Path
from typing import Any

from agentboard.config import Settings
from agentboard.services.api_diagnose import resolve_project

PRESETS = ("lint", "typecheck", "type-check", "build", "test")
MAX_OUTPUT = 20_000


class CheckService:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._lock = threading.Lock()

    def inspect(self, project_id: str | None = None) -> dict[str, Any]:
        project = resolve_project(self.settings, project_id)
        root = Path(project["path"])
        package_path = root / "package.json"
        if not package_path.is_file():
            return {
                "projectId": project["id"],
                "project": project,
                "root": str(root),
                "hasPackageJson": False,
                "manager": "",
                "scripts": {},
                "presets": [],
            }
        try:
            package = json.loads(package_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ValueError(f"package.json 无法读取：{exc}") from exc
        scripts = package.get("scripts")
        if not isinstance(scripts, dict):
            scripts = {}
        scripts = {str(key): str(value) for key, value in scripts.items()}
        manager = self._manager(root)
        return {
            "projectId": project["id"],
            "project": project,
            "root": str(root),
            "hasPackageJson": True,
            "manager": manager,
            "managerAvailable": bool(shutil.which(manager)),
            "scripts": scripts,
            "presets": [item for item in PRESETS if item in scripts],
        }

    @staticmethod
    def _manager(root: Path) -> str:
        if (root / "pnpm-lock.yaml").is_file():
            return "pnpm"
        if (root / "yarn.lock").is_file():
            return "yarn"
        if (root / "bun.lockb").is_file() or (root / "bun.lock").is_file():
            return "bun"
        if (root / "package-lock.json").is_file():
            return "npm"
        return "npm"

    def run(
        self,
        preset: str,
        project_id: str | None = None,
        timeout_seconds: int = 180,
    ) -> dict[str, Any]:
        preset = str(preset or "").strip()
        info = self.inspect(project_id)
        scripts = info.get("scripts") or {}
        if preset not in scripts:
            raise ValueError(
                f"脚本不存在：{preset}；可用：{', '.join(info.get('presets') or []) or '无'}"
            )
        manager = str(info["manager"])
        if not shutil.which(manager):
            raise ValueError(f"找不到包管理器：{manager}")
        command = [manager, "run", preset]
        timeout = max(10, min(int(timeout_seconds or 180), 600))
        started = time.monotonic()
        with self._lock:
            try:
                completed = subprocess.run(
                    ["cmd", "/c", *command] if os.name == "nt" else command,
                    cwd=info["root"],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=timeout,
                    check=False,
                )
                exit_code = completed.returncode
                stdout = completed.stdout or ""
                stderr = completed.stderr or ""
            except subprocess.TimeoutExpired as exc:
                stdout = (exc.stdout or "") if isinstance(exc.stdout, str) else ""
                stderr = (exc.stderr or "") if isinstance(exc.stderr, str) else ""
                return {
                    "ok": False,
                    "timeout": True,
                    "preset": preset,
                    "command": " ".join(command),
                    "cwd": info["root"],
                    "durationMs": int((time.monotonic() - started) * 1000),
                    "exitCode": None,
                    "stdout": stdout[-MAX_OUTPUT:],
                    "stderr": stderr[-MAX_OUTPUT:],
                }
        duration = int((time.monotonic() - started) * 1000)
        return {
            "ok": exit_code == 0,
            "timeout": False,
            "preset": preset,
            "command": " ".join(command),
            "cwd": info["root"],
            "durationMs": duration,
            "exitCode": exit_code,
            "stdout": stdout[-MAX_OUTPUT:],
            "stderr": stderr[-MAX_OUTPUT:],
        }
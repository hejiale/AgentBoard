"""Project-local check presets (lint / typecheck / build / test).

Only package.json scripts are executed. There is no arbitrary command input.
Every run is persisted to ``check_runs`` so Agent conclusions can cite a
checkRunId together with structured failures (Evidence Bundle).
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sqlite3
import subprocess
import threading
import time
import uuid
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator

from agentboard.config import Settings
from agentboard.services.api_diagnose import resolve_project
from agentboard.services.guardrails import CONFIG_NAMES, guard_runtime

PRESETS = ("lint", "typecheck", "type-check", "build", "test")
MAX_OUTPUT = 20_000
MAX_FAILURES = 100
_OVERLAY_CONFIG_EXTENSIONS = (".cjs", ".js")

_ESLINT_LOC_RE = re.compile(
    r"^\s+(\d+):(\d+)\s+(error|warning)\s+(.+?)(?:\s{2,}([\w@/-]+))?\s*$"
)
_TSC_RE = re.compile(r"^(.+?)\((\d+),(\d+)\):\s+(error|warning)\s+(.+)$")
_FILE_LOC_RE = re.compile(
    r"^(.+?\.[A-Za-z0-9]+):(\d+):(\d+)\s+(?:-\s+)?(error|warning)\s+(.+?)$"
)
_RULE_SUFFIX_RE = re.compile(r"\s{2,}([\w@/-]+)\s*$")
_HEADER_FILE_RE = re.compile(r"^(?:[A-Za-z]:[\\/].+|[\w./\\-]+)/?.*\.(?:[cm]?[jt]sx?|json|md|css)$")


def parse_check_failures(
    stdout: str,
    stderr: str,
    exit_code: int | None,
) -> list[dict[str, Any]]:
    """Extract structured failures from common ESLint / tsc / generic output."""

    failures: list[dict[str, Any]] = []
    seen: set[tuple[str, Any, Any, str]] = set()
    current_file = ""

    def add(
        file: str,
        line: int | None,
        column: int | None,
        message: str,
        rule: str = "",
    ) -> None:
        text = message.strip()[:1000]
        if not text:
            return
        key = (file, line, column, text)
        if key in seen:
            return
        seen.add(key)
        failures.append(
            {
                "file": file,
                "line": line,
                "column": column,
                "message": text,
                "rule": rule,
            }
        )

    for raw in (stdout or "").splitlines() + (stderr or "").splitlines():
        line = raw.rstrip()
        stripped = line.strip()
        if not stripped:
            continue
        if not line[:1].isspace() and _HEADER_FILE_RE.match(stripped) and ":" not in stripped[-6:]:
            current_file = stripped
            continue
        tsc = _TSC_RE.match(stripped)
        if tsc:
            add(tsc.group(1), int(tsc.group(2)), int(tsc.group(3)), tsc.group(5), "typescript")
        else:
            lint_loc = _ESLINT_LOC_RE.match(line)
            if lint_loc:
                message = lint_loc.group(4).strip()
                rule = lint_loc.group(5) or ""
                if not rule:
                    suffix = _RULE_SUFFIX_RE.search(message)
                    if suffix:
                        rule = suffix.group(1)
                        message = message[: suffix.start()].strip()
                add(
                    current_file,
                    int(lint_loc.group(1)),
                    int(lint_loc.group(2)),
                    message,
                    rule,
                )
                continue
            file_loc = _FILE_LOC_RE.match(stripped)
            if file_loc:
                message = file_loc.group(5).strip()
                rule = ""
                suffix = _RULE_SUFFIX_RE.search(message)
                if suffix:
                    rule = suffix.group(1)
                    message = message[: suffix.start()].strip()
                add(
                    file_loc.group(1),
                    int(file_loc.group(2)),
                    int(file_loc.group(3)),
                    message,
                    rule,
                )
        if len(failures) >= MAX_FAILURES:
            break

    if not failures and exit_code not in (0, None):
        combined = (stderr or "").strip() or (stdout or "").strip()
        first = next(
            (
                item.strip()
                for item in combined.splitlines()
                if item.strip() and any(
                    word in item.lower()
                    for word in ("error", "failed", "failure", "exception", "错误", "失败")
                )
            ),
            "",
        )
        if not first:
            first = next((item.strip() for item in combined.splitlines() if item.strip()), "")
        if first:
            add("", None, None, first[:500], "exit-code")
    return failures[:MAX_FAILURES]


def _guard_targets(root: Path) -> list[tuple[Path, Path]]:
    """Return ``(app_dir, eslint_config)`` pairs that receive the global guard."""

    targets: list[tuple[Path, Path]] = []
    apps_dir = root / "apps"
    if apps_dir.is_dir():
        for app_dir in sorted(path for path in apps_dir.iterdir() if path.is_dir()):
            if not (app_dir / "src").is_dir():
                continue
            config_path = next(
                (
                    app_dir / name
                    for name in CONFIG_NAMES
                    if (app_dir / name).is_file()
                ),
                None,
            )
            if config_path is not None:
                targets.append((app_dir, config_path))
    if not targets and (root / "src").is_dir():
        config_path = next(
            (root / name for name in CONFIG_NAMES if (root / name).is_file()),
            None,
        )
        if config_path is not None:
            targets.append((root, config_path))
    return targets


def _eslint_entry(root: Path, app_dir: Path) -> Path | None:
    candidates = (
        app_dir / "node_modules" / "eslint" / "bin" / "eslint.js",
        root / "node_modules" / "eslint" / "bin" / "eslint.js",
    )
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return None


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


class CheckService:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.path = settings.db_path
        self._lock = threading.Lock()
        self._db_lock = threading.RLock()
        self._init_db()

    # ------------------------------------------------------------- storage
    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=10)
        connection.row_factory = sqlite3.Row
        return connection

    @contextmanager
    def _db(self) -> Iterator[sqlite3.Connection]:
        connection = self._connect()
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def _init_db(self) -> None:
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        with self._db_lock, self._db() as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS check_runs (
                    id          TEXT PRIMARY KEY,
                    project_id  TEXT NOT NULL,
                    preset      TEXT NOT NULL,
                    command     TEXT NOT NULL DEFAULT '',
                    cwd         TEXT NOT NULL DEFAULT '',
                    ok          INTEGER NOT NULL DEFAULT 0,
                    timeout     INTEGER NOT NULL DEFAULT 0,
                    exit_code   INTEGER,
                    duration_ms INTEGER NOT NULL DEFAULT 0,
                    failures    TEXT NOT NULL DEFAULT '[]',
                    stdout      TEXT NOT NULL DEFAULT '',
                    stderr      TEXT NOT NULL DEFAULT '',
                    created_at  TEXT NOT NULL
                )
                """
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_check_runs_project "
                "ON check_runs(project_id, created_at DESC)"
            )

    @staticmethod
    def _row_to_record(row: sqlite3.Row, *, full: bool = True) -> dict[str, Any]:
        try:
            failures = json.loads(row["failures"] or "[]")
        except (TypeError, json.JSONDecodeError):
            failures = []
        record: dict[str, Any] = {
            "id": row["id"],
            "checkRunId": row["id"],
            "projectId": row["project_id"],
            "preset": row["preset"],
            "command": row["command"],
            "cwd": row["cwd"],
            "ok": bool(row["ok"]),
            "timeout": bool(row["timeout"]),
            "exitCode": row["exit_code"],
            "durationMs": row["duration_ms"],
            "failures": failures if isinstance(failures, list) else [],
            "failureCount": len(failures) if isinstance(failures, list) else 0,
            "createdAt": row["created_at"],
        }
        if full:
            record["stdout"] = row["stdout"]
            record["stderr"] = row["stderr"]
        else:
            record["stdoutTail"] = str(row["stdout"])[-1000:]
            record["stderrTail"] = str(row["stderr"])[-1000:]
        return record

    def _persist(
        self,
        project_id: str,
        result: dict[str, Any],
    ) -> dict[str, Any]:
        run_id = f"chk-{uuid.uuid4().hex[:12]}"
        created_at = _now()
        failures = result.get("failures") or []
        with self._db_lock, self._db() as connection:
            connection.execute(
                """
                INSERT INTO check_runs
                    (id, project_id, preset, command, cwd, ok, timeout,
                     exit_code, duration_ms, failures, stdout, stderr, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run_id,
                    project_id,
                    str(result.get("preset") or ""),
                    str(result.get("command") or ""),
                    str(result.get("cwd") or ""),
                    1 if result.get("ok") else 0,
                    1 if result.get("timeout") else 0,
                    result.get("exitCode"),
                    int(result.get("durationMs") or 0),
                    json.dumps(failures, ensure_ascii=False),
                    str(result.get("stdout") or "")[-MAX_OUTPUT:],
                    str(result.get("stderr") or "")[-MAX_OUTPUT:],
                    created_at,
                ),
            )
        return {
            **result,
            "id": run_id,
            "checkRunId": run_id,
            "failureCount": len(failures),
            "createdAt": created_at,
        }

    def list_runs(
        self,
        project_id: str | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        query = "SELECT * FROM check_runs"
        params: list[Any] = []
        if project_id:
            query += " WHERE project_id = ?"
            params.append(project_id)
        query += " ORDER BY created_at DESC LIMIT ?"
        params.append(max(1, min(int(limit or 50), 200)))
        with self._db_lock, self._db() as connection:
            rows = connection.execute(query, params).fetchall()
        return [self._row_to_record(row, full=False) for row in rows]

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        with self._db_lock, self._db() as connection:
            row = connection.execute(
                "SELECT * FROM check_runs WHERE id = ?", (run_id,)
            ).fetchone()
        return self._row_to_record(row, full=True) if row else None

    # ------------------------------------------------------------- inspect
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

    def _run_guard_lint(
        self,
        project_root: str,
        timeout_seconds: int,
    ) -> tuple[list[dict[str, Any]], list[str]]:
        """Run the global agent-guard overlay without touching project config."""

        runtime = guard_runtime(self.settings)
        if not runtime:
            return [], []
        root = Path(project_root)
        node = shutil.which("node")
        if not node:
            return [], []
        targets = _guard_targets(root)
        if not targets:
            return [], []
        failures: list[dict[str, Any]] = []
        errors: list[str] = []
        seen: set[tuple[str, Any, Any, str]] = set()
        for app_dir, config_path in targets:
            if config_path.suffix.lower() not in _OVERLAY_CONFIG_EXTENSIONS:
                continue
            eslint_js = _eslint_entry(root, app_dir)
            if eslint_js is None:
                continue
            env = os.environ.copy()
            env["AGENTBOARD_BASE_ESLINT_CONFIG"] = str(config_path)
            env["AGENTBOARD_GUARD_SOURCE"] = runtime["source"]
            command = [
                node,
                str(eslint_js),
                "src",
                "--config",
                runtime["overlay"],
                "--no-cache",
                "--report-unused-disable-directives",
                "--max-warnings",
                "0",
            ]
            try:
                completed = subprocess.run(
                    command,
                    cwd=str(app_dir),
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=timeout_seconds,
                    check=False,
                    env=env,
                )
            except subprocess.TimeoutExpired:
                errors.append(f"全局护栏 lint 超时：{app_dir.name}")
                continue
            except OSError as exc:
                errors.append(f"全局护栏 lint 无法执行：{exc}")
                continue
            app_failures = parse_check_failures(
                completed.stdout or "",
                completed.stderr or "",
                completed.returncode,
            )
            if app_failures:
                for item in app_failures:
                    file_name = str(item.get("file") or "")
                    if file_name and not Path(file_name).is_absolute():
                        item = {
                            **item,
                            "file": str((app_dir / file_name).resolve()),
                        }
                    key = (
                        str(item.get("file") or ""),
                        item.get("line"),
                        item.get("column"),
                        str(item.get("message") or ""),
                    )
                    if key in seen:
                        continue
                    seen.add(key)
                    failures.append(item)
                continue
            if completed.returncode != 0:
                detail = (
                    (completed.stderr or "") + "\n" + (completed.stdout or "")
                ).strip()
                first = next(
                    (line.strip() for line in detail.splitlines() if line.strip()),
                    f"exit code {completed.returncode}",
                )
                errors.append(f"全局护栏 lint 异常（{app_dir.name}）：{first[:300]}")
        return failures[:MAX_FAILURES], errors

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
        timed_out = False
        exit_code: int | None = None
        stdout = ""
        stderr = ""
        guard_failures: list[dict[str, Any]] = []
        guard_errors: list[str] = []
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
                timed_out = True
                stdout = (exc.stdout or "") if isinstance(exc.stdout, str) else ""
                stderr = (exc.stderr or "") if isinstance(exc.stderr, str) else ""
            if preset == "lint" and not timed_out:
                guard_failures, guard_errors = self._run_guard_lint(
                    str(info["root"]), timeout
                )
        duration = int((time.monotonic() - started) * 1000)
        failures = parse_check_failures(stdout, stderr, exit_code)
        existing = {
            (
                str(item.get("file") or ""),
                item.get("line"),
                item.get("column"),
                str(item.get("message") or ""),
            )
            for item in failures
        }
        for item in guard_failures:
            key = (
                str(item.get("file") or ""),
                item.get("line"),
                item.get("column"),
                str(item.get("message") or ""),
            )
            if key in existing:
                continue
            existing.add(key)
            failures.append(item)
        for error in guard_errors:
            failures.append(
                {
                    "file": "",
                    "line": None,
                    "column": None,
                    "message": error,
                    "rule": "agent-guard",
                }
            )
        failures = failures[:MAX_FAILURES]
        if guard_failures:
            stdout = (
                stdout + f"\n[agent-guard] 全局护栏检查发现 {len(guard_failures)} 个问题\n"
            )[-MAX_OUTPUT:]
        if guard_errors:
            stderr = (stderr + "\n[agent-guard] " + "; ".join(guard_errors))[
                -MAX_OUTPUT:
            ]
        result = {
            "ok": exit_code == 0
            and not timed_out
            and not guard_failures
            and not guard_errors,
            "timeout": timed_out,
            "preset": preset,
            "command": " ".join(command),
            "cwd": info["root"],
            "durationMs": duration,
            "exitCode": None if timed_out else exit_code,
            "failures": failures,
            "stdout": stdout[-MAX_OUTPUT:],
            "stderr": stderr[-MAX_OUTPUT:],
        }
        return self._persist(str(info["projectId"]), result)

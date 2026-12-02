"""SQLite-backed test-case definitions."""

from __future__ import annotations

import sqlite3
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator

from agentboard.config import Settings
from agentboard.services.secret_store import protect_secret, unprotect_secret
from agentboard.services.test_steps import count_steps, normalize_steps


class TestCaseStore:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.path = settings.db_path
        self._lock = threading.RLock()
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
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
        with self._lock, self._db() as connection:
            connection.execute("PRAGMA journal_mode = WAL")
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS test_cases (
                    id              TEXT PRIMARY KEY,
                    project_id      TEXT NOT NULL,
                    name            TEXT NOT NULL,
                    url             TEXT NOT NULL,
                    description     TEXT NOT NULL DEFAULT '',
                    steps           TEXT NOT NULL DEFAULT '',
                    username        TEXT NOT NULL DEFAULT '',
                    password_secret TEXT NOT NULL DEFAULT '',
                    tags            TEXT NOT NULL DEFAULT '',
                    created_at      TEXT NOT NULL,
                    updated_at      TEXT NOT NULL
                )
                """
            )
            self._ensure_column(
                connection, "test_cases", "tags", "TEXT NOT NULL DEFAULT ''"
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_test_cases_project "
                "ON test_cases(project_id, updated_at DESC)"
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS test_runs (
                    id            TEXT PRIMARY KEY,
                    case_id       TEXT NOT NULL,
                    project_id    TEXT NOT NULL,
                    status        TEXT NOT NULL,
                    started_at    TEXT NOT NULL,
                    finished_at   TEXT,
                    duration_ms   INTEGER,
                    error         TEXT NOT NULL DEFAULT '',
                    login_ok      INTEGER NOT NULL DEFAULT 0,
                    login_message TEXT NOT NULL DEFAULT '',
                    page_url      TEXT,
                    page_title    TEXT,
                    http_status   INTEGER
                )
                """
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_test_runs_case "
                "ON test_runs(case_id, started_at DESC)"
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS test_run_steps (
                    id          INTEGER PRIMARY KEY AUTOINCREMENT,
                    run_id      TEXT NOT NULL,
                    step_index  INTEGER NOT NULL,
                    action      TEXT NOT NULL,
                    raw         TEXT NOT NULL,
                    status      TEXT NOT NULL,
                    duration_ms INTEGER NOT NULL DEFAULT 0,
                    error       TEXT NOT NULL DEFAULT ''
                )
                """
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS test_run_events (
                    id       INTEGER PRIMARY KEY AUTOINCREMENT,
                    run_id   TEXT NOT NULL,
                    kind     TEXT NOT NULL,
                    level    TEXT NOT NULL,
                    text     TEXT NOT NULL,
                    url      TEXT,
                    resource TEXT,
                    status   INTEGER,
                    at       TEXT NOT NULL
                )
                """
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_test_run_events_run "
                "ON test_run_events(run_id, id)"
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS test_run_artifacts (
                    id     INTEGER PRIMARY KEY AUTOINCREMENT,
                    run_id TEXT NOT NULL,
                    kind   TEXT NOT NULL,
                    path   TEXT NOT NULL,
                    bytes  INTEGER NOT NULL DEFAULT 0,
                    sha256 TEXT NOT NULL DEFAULT ''
                )
                """
            )
            connection.execute(
                "UPDATE test_runs SET status = 'error', error = ?, finished_at = ? "
                "WHERE status = 'running'",
                (
                    "AgentBoard 重启，执行已中断",
                    datetime.now().isoformat(timespec="seconds"),
                ),
            )

    @staticmethod
    def _ensure_column(
        connection: sqlite3.Connection, table: str, column: str, definition: str
    ) -> None:
        columns = {
            str(row["name"]) for row in connection.execute(f"PRAGMA table_info({table})")
        }
        if column not in columns:
            connection.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")

    def list(
        self, project_id: str | None = None, keyword: str | None = None
    ) -> list[dict[str, Any]]:
        query = (
            "SELECT id, project_id, name, url, steps, username, password_secret, "
            "tags, created_at, updated_at FROM test_cases"
        )
        clauses: list[str] = []
        params: list[Any] = []
        if project_id:
            clauses.append("project_id = ?")
            params.append(project_id)
        if keyword:
            clauses.append(
                "(name LIKE ? OR url LIKE ? OR description LIKE ? OR steps LIKE ? OR tags LIKE ?)"
            )
            like = f"%{keyword.strip()}%"
            params.extend([like, like, like, like, like])
        if clauses:
            query += " WHERE " + " AND ".join(clauses)
        query += " ORDER BY updated_at DESC"
        with self._lock, self._db() as connection:
            rows = connection.execute(query, params).fetchall()
        return [self._summary(row) for row in rows]

    def get(self, case_id: str) -> dict[str, Any] | None:
        with self._lock, self._db() as connection:
            row = connection.execute(
                "SELECT * FROM test_cases WHERE id = ?", (case_id,)
            ).fetchone()
        return self._detail(row) if row else None

    def create(self, payload: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
        steps, warnings = normalize_steps(payload.get("steps"))
        now = datetime.now().isoformat(timespec="seconds")
        case_id = f"tc-{uuid.uuid4().hex[:12]}"
        with self._lock, self._db() as connection:
            connection.execute(
                """
                INSERT INTO test_cases (
                    id, project_id, name, url, description, steps,
                    username, password_secret, tags, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    case_id,
                    str(payload["projectId"]).strip(),
                    str(payload["name"]).strip(),
                    str(payload["url"]).strip(),
                    str(payload.get("description") or "").strip(),
                    steps,
                    str(payload.get("username") or "").strip(),
                    protect_secret(payload.get("password")),
                    str(payload.get("tags") or "").strip(),
                    now,
                    now,
                ),
            )
        return self.get(case_id) or {}, warnings

    def update(
        self, case_id: str, payload: dict[str, Any]
    ) -> tuple[dict[str, Any], list[str]]:
        existing = self.get(case_id)
        if existing is None:
            raise ValueError("测试用例不存在")
        steps, warnings = normalize_steps(payload.get("steps"))
        now = datetime.now().isoformat(timespec="seconds")
        with self._lock, self._db() as connection:
            row = connection.execute(
                "SELECT password_secret FROM test_cases WHERE id = ?", (case_id,)
            ).fetchone()
            password_secret = row["password_secret"] if row else ""
            incoming_password = payload.get("password")
            if incoming_password is not None and str(incoming_password).strip():
                password_secret = protect_secret(str(incoming_password))
            connection.execute(
                """
                UPDATE test_cases SET
                    project_id = ?, name = ?, url = ?, description = ?, steps = ?,
                    username = ?, password_secret = ?, tags = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    str(payload["projectId"]).strip(),
                    str(payload["name"]).strip(),
                    str(payload["url"]).strip(),
                    str(payload.get("description") or "").strip(),
                    steps,
                    str(payload.get("username") or "").strip(),
                    password_secret,
                    str(payload.get("tags") or "").strip(),
                    now,
                    case_id,
                ),
            )
        return self.get(case_id) or {}, warnings

    def delete(self, case_id: str) -> None:
        with self._lock, self._db() as connection:
            cursor = connection.execute("DELETE FROM test_cases WHERE id = ?", (case_id,))
        if cursor.rowcount == 0:
            raise ValueError("测试用例不存在")

    def password_for_case(self, case_id: str) -> str:
        with self._lock, self._db() as connection:
            row = connection.execute(
                "SELECT password_secret FROM test_cases WHERE id = ?", (case_id,)
            ).fetchone()
        return unprotect_secret(row["password_secret"] if row else "")

    # ------------------------------------------------------------- run audit
    def create_run(self, case_id: str, project_id: str) -> dict[str, Any]:
        run_id = f"run-{uuid.uuid4().hex[:12]}"
        now = datetime.now().isoformat(timespec="seconds")
        with self._lock, self._db() as connection:
            connection.execute(
                """
                INSERT INTO test_runs (
                    id, case_id, project_id, status, started_at
                ) VALUES (?, ?, ?, 'running', ?)
                """,
                (run_id, case_id, project_id, now),
            )
        return self.get_run(run_id) or {}

    def finish_run(
        self,
        run_id: str,
        *,
        status: str,
        duration_ms: int,
        error: str = "",
        login_ok: bool = False,
        login_message: str = "",
        page_url: str | None = None,
        page_title: str | None = None,
        http_status: int | None = None,
    ) -> None:
        with self._lock, self._db() as connection:
            connection.execute(
                """
                UPDATE test_runs SET
                    status = ?, finished_at = ?, duration_ms = ?, error = ?,
                    login_ok = ?, login_message = ?,
                    page_url = ?, page_title = ?, http_status = ?
                WHERE id = ?
                """,
                (
                    status,
                    datetime.now().isoformat(timespec="seconds"),
                    duration_ms,
                    error,
                    int(login_ok),
                    login_message,
                    page_url,
                    page_title,
                    http_status,
                    run_id,
                ),
            )

    def add_run_step(
        self,
        run_id: str,
        *,
        step_index: int,
        action: str,
        raw: str,
        status: str,
        duration_ms: int = 0,
        error: str = "",
    ) -> None:
        with self._lock, self._db() as connection:
            connection.execute(
                """
                INSERT INTO test_run_steps (
                    run_id, step_index, action, raw, status, duration_ms, error
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (run_id, step_index, action, raw, status, duration_ms, error),
            )

    def add_run_event(self, run_id: str, event: dict[str, Any]) -> None:
        with self._lock, self._db() as connection:
            connection.execute(
                """
                INSERT INTO test_run_events (
                    run_id, kind, level, text, url, resource, status, at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run_id,
                    str(event.get("kind") or "console"),
                    str(event.get("level") or "info"),
                    str(event.get("text") or ""),
                    event.get("url"),
                    event.get("resource"),
                    event.get("status"),
                    str(event.get("at") or datetime.now().isoformat(timespec="milliseconds")),
                ),
            )

    def add_run_artifact(
        self,
        run_id: str,
        *,
        kind: str,
        path: str,
        bytes_size: int = 0,
        sha256: str = "",
    ) -> None:
        with self._lock, self._db() as connection:
            connection.execute(
                """
                INSERT INTO test_run_artifacts (
                    run_id, kind, path, bytes, sha256
                ) VALUES (?, ?, ?, ?, ?)
                """,
                (run_id, kind, path, bytes_size, sha256),
            )

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        with self._lock, self._db() as connection:
            run = connection.execute(
                "SELECT * FROM test_runs WHERE id = ?", (run_id,)
            ).fetchone()
            if run is None:
                return None
            steps = connection.execute(
                "SELECT * FROM test_run_steps WHERE run_id = ? ORDER BY step_index, id",
                (run_id,),
            ).fetchall()
            events = connection.execute(
                "SELECT * FROM test_run_events WHERE run_id = ? ORDER BY id",
                (run_id,),
            ).fetchall()
            artifacts = connection.execute(
                "SELECT * FROM test_run_artifacts WHERE run_id = ? ORDER BY id",
                (run_id,),
            ).fetchall()
        return self._run_detail(run, steps, events, artifacts)

    def list_runs(
        self,
        case_id: str | None = None,
        project_id: str | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        query = "SELECT * FROM test_runs"
        clauses: list[str] = []
        params: list[Any] = []
        if case_id:
            clauses.append("case_id = ?")
            params.append(case_id)
        if project_id:
            clauses.append("project_id = ?")
            params.append(project_id)
        if clauses:
            query += " WHERE " + " AND ".join(clauses)
        query += " ORDER BY started_at DESC LIMIT ?"
        params.append(max(1, min(limit, 200)))
        with self._lock, self._db() as connection:
            rows = connection.execute(query, params).fetchall()
        return [self._run_summary(row) for row in rows]

    @staticmethod
    def _run_summary(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"],
            "caseId": row["case_id"],
            "projectId": row["project_id"],
            "status": row["status"],
            "startedAt": row["started_at"],
            "finishedAt": row["finished_at"],
            "durationMs": row["duration_ms"],
            "error": row["error"],
            "pageUrl": row["page_url"],
            "httpStatus": row["http_status"],
        }

    @classmethod
    def _run_detail(
        cls,
        run: sqlite3.Row,
        steps: list[sqlite3.Row],
        events: list[sqlite3.Row],
        artifacts: list[sqlite3.Row],
    ) -> dict[str, Any]:
        detail = cls._run_summary(run)
        detail.update(
            {
                "login": {
                    "ok": bool(run["login_ok"]),
                    "message": run["login_message"] or "",
                },
                "page": {
                    "url": run["page_url"],
                    "title": run["page_title"],
                    "status": run["http_status"],
                },
                "steps": [
                    {
                        "index": step["step_index"],
                        "action": step["action"],
                        "raw": step["raw"],
                        "status": step["status"],
                        "durationMs": step["duration_ms"],
                        "error": step["error"],
                    }
                    for step in steps
                ],
                "events": [
                    {
                        "kind": event["kind"],
                        "level": event["level"],
                        "text": event["text"],
                        "url": event["url"],
                        "resource": event["resource"],
                        "status": event["status"],
                        "at": event["at"],
                    }
                    for event in events
                ],
                "artifacts": [
                    {
                        "kind": artifact["kind"],
                        "file": Path(artifact["path"]).name,
                        "path": artifact["path"],
                        "bytes": artifact["bytes"],
                        "url": (
                            f"/api/test-cases/runs/{run['id']}/artifacts/"
                            f"{Path(artifact['path']).name}"
                        ),
                    }
                    for artifact in artifacts
                ],
            }
        )
        return detail

    @staticmethod
    def _summary(row: sqlite3.Row) -> dict[str, Any]:
        steps = row["steps"] or ""
        return {
            "id": row["id"],
            "projectId": row["project_id"],
            "name": row["name"],
            "url": row["url"],
            "stepCount": count_steps(steps),
            "username": row["username"],
            "hasPassword": bool(row["password_secret"]),
            "tags": row["tags"] or "",
            "createdAt": row["created_at"],
            "updatedAt": row["updated_at"],
        }

    @classmethod
    def _detail(cls, row: sqlite3.Row) -> dict[str, Any]:
        detail = cls._summary(row)
        detail["description"] = row["description"] or ""
        detail["steps"] = row["steps"] or ""
        return detail
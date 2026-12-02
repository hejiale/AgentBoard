"""Prompt snippets and OpenCode command templates."""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime
from typing import Any, Iterator

from agentboard.config import Settings
from agentboard.services.frontmatter import split_frontmatter

COMMAND_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._/-]*$")
VARIABLE_RE = re.compile(r"\{\{\s*([A-Za-z_][A-Za-z0-9_]*)\s*\}\}")
KINDS = {"snippet", "command"}


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _hash(value: str) -> str:
    return hashlib.sha1(value.encode("utf-8")).hexdigest()


def _json(value: Any) -> Any:
    try:
        return json.loads(value or "null")
    except (TypeError, json.JSONDecodeError):
        return None


def variables_of(body: str) -> list[str]:
    return list(dict.fromkeys(VARIABLE_RE.findall(body or "")))


def estimate_tokens(text: str) -> int:
    cjk = sum(1 for char in text if "\u4e00" <= char <= "\u9fff")
    words = len(re.findall(r"[A-Za-z0-9_]+", text))
    return max(1, cjk + words)


def validate_command_id(value: str) -> str:
    command_id = str(value or "").strip().strip("/")
    if not command_id or not COMMAND_ID_RE.match(command_id):
        raise ValueError(
            "命令 ID 只能包含小写字母、数字、-、_、.、/，且不能以 / 开头"
        )
    if ".." in command_id.split("/"):
        raise ValueError("命令 ID 不能包含 ..")
    return command_id


def render_command(entry: dict[str, Any]) -> str:
    meta = entry.get("meta") or {}
    lines: list[str] = []
    frontmatter: list[str] = []
    description = str(entry.get("description") or "").strip()
    if description:
        frontmatter.append(f"description: {json.dumps(description, ensure_ascii=False)}")
    agent = str(meta.get("agent") or "").strip()
    if agent:
        frontmatter.append(f"agent: {json.dumps(agent, ensure_ascii=False)}")
    model = str(meta.get("model") or "").strip()
    if model:
        frontmatter.append(f"model: {json.dumps(model, ensure_ascii=False)}")
    if meta.get("subagent") is True:
        frontmatter.append("subagent: true")
    if frontmatter:
        lines.extend(["---", *frontmatter, "---", ""])
    lines.append(str(entry.get("body") or "").rstrip())
    lines.append("")
    return "\n".join(lines)


class PromptStore:
    """SQLite-backed prompt snippets, commands and versions."""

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
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS prompt_entries (
                    id          TEXT PRIMARY KEY,
                    project_id  TEXT NOT NULL DEFAULT '',
                    scope       TEXT NOT NULL,
                    kind        TEXT NOT NULL,
                    command_id  TEXT NOT NULL DEFAULT '',
                    title       TEXT NOT NULL,
                    description TEXT NOT NULL DEFAULT '',
                    body        TEXT NOT NULL,
                    tags        TEXT NOT NULL DEFAULT '',
                    variables   TEXT NOT NULL DEFAULT '[]',
                    meta_json   TEXT NOT NULL DEFAULT '{}',
                    created_at  TEXT NOT NULL,
                    updated_at  TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_prompt_entries_scope
                    ON prompt_entries(scope, project_id, kind, updated_at DESC);
                CREATE UNIQUE INDEX IF NOT EXISTS idx_prompt_command_unique
                    ON prompt_entries(scope, project_id, command_id)
                    WHERE kind = 'command';
                CREATE TABLE IF NOT EXISTS prompt_versions (
                    id           INTEGER PRIMARY KEY AUTOINCREMENT,
                    entry_id     TEXT NOT NULL,
                    body         TEXT NOT NULL,
                    description  TEXT NOT NULL DEFAULT '',
                    content_hash TEXT NOT NULL,
                    note         TEXT NOT NULL DEFAULT '',
                    created_at   TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_prompt_versions_entry
                    ON prompt_versions(entry_id, id DESC);
                """
            )

    # ------------------------------------------------------------------ CRUD
    def list(
        self,
        *,
        scope: str | None = None,
        project_id: str | None = None,
        kind: str | None = None,
        keyword: str | None = None,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if scope:
            clauses.append("scope = ?")
            params.append(scope)
        if project_id is not None:
            clauses.append("project_id = ?")
            params.append(project_id)
        if kind:
            clauses.append("kind = ?")
            params.append(kind)
        if keyword:
            like = f"%{keyword.strip()}%"
            clauses.append(
                "(title LIKE ? OR description LIKE ? OR body LIKE ? OR tags LIKE ? "
                "OR command_id LIKE ?)"
            )
            params.extend([like, like, like, like, like])
        where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        with self._lock, self._db() as connection:
            rows = connection.execute(
                f"SELECT * FROM prompt_entries{where} ORDER BY updated_at DESC, title",
                params,
            ).fetchall()
        return [self._summary(row) for row in rows]

    def get(self, entry_id: str) -> dict[str, Any] | None:
        with self._lock, self._db() as connection:
            row = connection.execute(
                "SELECT * FROM prompt_entries WHERE id = ?", (entry_id,)
            ).fetchone()
        return self._detail(row) if row else None

    def create(self, payload: dict[str, Any]) -> dict[str, Any]:
        scope, project_id, kind, command_id, title, description, body, tags, meta = (
            self._validate(payload)
        )
        entry_id = f"pr-{uuid.uuid4().hex[:12]}"
        now = _now()
        with self._lock, self._db() as connection:
            try:
                connection.execute(
                    """
                    INSERT INTO prompt_entries (
                        id, project_id, scope, kind, command_id, title,
                        description, body, tags, variables, meta_json,
                        created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        entry_id,
                        project_id,
                        scope,
                        kind,
                        command_id,
                        title,
                        description,
                        body,
                        tags,
                        json.dumps(variables_of(body), ensure_ascii=False),
                        json.dumps(meta, ensure_ascii=False),
                        now,
                        now,
                    ),
                )
            except sqlite3.IntegrityError as exc:
                raise ValueError(f"命令 ID 已存在：{command_id}") from exc
            self._insert_version(connection, entry_id, body, description, "create")
        return self.get(entry_id) or {}

    def update(self, entry_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        existing = self.get(entry_id)
        if existing is None:
            raise ValueError("Prompt 不存在")
        scope, project_id, kind, command_id, title, description, body, tags, meta = (
            self._validate(payload, update=True)
        )
        if existing["kind"] != kind:
            raise ValueError("Prompt 类型不能修改")
        if existing["kind"] == "command" and existing.get("commandId") != command_id:
            raise ValueError("命令创建后不能修改 ID，请新建命令")
        if existing["kind"] == "command" and (
            existing["scope"] != scope
            or (existing.get("projectId") or "") != project_id
        ):
            raise ValueError("命令创建后不能修改作用域或项目，请新建命令")
        now = _now()
        with self._lock, self._db() as connection:
            connection.execute(
                """
                UPDATE prompt_entries SET
                    project_id = ?, scope = ?, command_id = ?, title = ?,
                    description = ?, body = ?, tags = ?, variables = ?,
                    meta_json = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    project_id,
                    scope,
                    command_id,
                    title,
                    description,
                    body,
                    tags,
                    json.dumps(variables_of(body), ensure_ascii=False),
                    json.dumps(meta, ensure_ascii=False),
                    now,
                    entry_id,
                ),
            )
            self._insert_version(
                connection,
                entry_id,
                body,
                description,
                "update",
            )
        return self.get(entry_id) or {}

    def delete(self, entry_id: str) -> None:
        with self._lock, self._db() as connection:
            cursor = connection.execute(
                "DELETE FROM prompt_entries WHERE id = ?", (entry_id,)
            )
            connection.execute(
                "DELETE FROM prompt_versions WHERE entry_id = ?", (entry_id,)
            )
        if cursor.rowcount == 0:
            raise ValueError("Prompt 不存在")

    def snapshot(self, entry_id: str) -> dict[str, Any]:
        """Capture a row plus its latest version id for compensating rollback."""
        with self._lock, self._db() as connection:
            row = connection.execute(
                "SELECT * FROM prompt_entries WHERE id = ?", (entry_id,)
            ).fetchone()
            if row is None:
                raise ValueError("Prompt 不存在")
            last_version = connection.execute(
                "SELECT COALESCE(MAX(id), 0) FROM prompt_versions WHERE entry_id = ?",
                (entry_id,),
            ).fetchone()[0]
        return {"entry": dict(row), "lastVersionId": int(last_version)}

    def restore_snapshot(self, snapshot: dict[str, Any]) -> None:
        """Restore a snapshot after a failed file apply (DB compensation)."""
        entry = snapshot.get("entry") or {}
        entry_id = str(entry.get("id") or "")
        if not entry_id:
            raise ValueError("Prompt 快照无效")
        last_version = int(snapshot.get("lastVersionId") or 0)
        with self._lock, self._db() as connection:
            connection.execute(
                """
                UPDATE prompt_entries SET
                    project_id = ?, scope = ?, kind = ?, command_id = ?,
                    title = ?, description = ?, body = ?, tags = ?,
                    variables = ?, meta_json = ?, created_at = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    entry.get("project_id", ""),
                    entry.get("scope", "global"),
                    entry.get("kind", "snippet"),
                    entry.get("command_id", ""),
                    entry.get("title", ""),
                    entry.get("description", ""),
                    entry.get("body", ""),
                    entry.get("tags", ""),
                    entry.get("variables", "[]"),
                    entry.get("meta_json", "{}"),
                    entry.get("created_at", _now()),
                    entry.get("updated_at", _now()),
                    entry_id,
                ),
            )
            connection.execute(
                "DELETE FROM prompt_versions WHERE entry_id = ? AND id > ?",
                (entry_id, last_version),
            )

    def reconcile_command_file(
        self,
        scope: str,
        project_id: str | None,
        command_id: str,
        markdown: str,
    ) -> str:
        """Re-import a command file after a history rollback."""
        meta, body, _ = split_frontmatter(markdown)
        body = body.strip()
        if not body:
            return "skipped"
        project_id = self._validate_project_scope(scope, project_id)
        description = str(meta.get("description") or "").strip()
        command_meta = {
            "agent": str(meta.get("agent") or "").strip(),
            "model": str(meta.get("model") or "").strip(),
            "subagent": bool(meta.get("subagent")),
        }
        with self._lock, self._db() as connection:
            row = connection.execute(
                """
                SELECT id FROM prompt_entries
                WHERE kind = 'command' AND scope = ? AND project_id = ?
                  AND command_id = ?
                """,
                (scope, project_id, command_id),
            ).fetchone()
        if row is None:
            self.create(
                {
                    "scope": scope,
                    "projectId": project_id,
                    "kind": "command",
                    "commandId": command_id,
                    "title": command_id,
                    "description": description,
                    "body": body,
                    "tags": "",
                    "meta": command_meta,
                }
            )
            return "created"
        existing = self.get(str(row["id"]))
        if existing is None:
            return "missing"
        if (
            existing.get("body") == body
            and existing.get("description") == description
            and existing.get("meta") == command_meta
        ):
            return "unchanged"
        self.update(
            str(row["id"]),
            {
                "scope": scope,
                "projectId": project_id,
                "kind": "command",
                "commandId": command_id,
                "title": existing.get("title") or command_id,
                "description": description,
                "body": body,
                "tags": existing.get("tags") or "",
                "meta": command_meta,
            },
        )
        return "updated"

    def remove_command_entry(
        self, scope: str, project_id: str | None, command_id: str
    ) -> str:
        """Delete a prompt row after a history rollback removed its command file."""
        project_id = self._validate_project_scope(scope, project_id)
        with self._lock, self._db() as connection:
            row = connection.execute(
                """
                SELECT id FROM prompt_entries
                WHERE kind = 'command' AND scope = ? AND project_id = ?
                  AND command_id = ?
                """,
                (scope, project_id, command_id),
            ).fetchone()
        if row is None:
            return "missing"
        self.delete(str(row["id"]))
        return "deleted"

    def _validate_project_scope(self, scope: str, project_id: str | None) -> str:
        if scope not in {"global", "project"}:
            raise ValueError("作用域只能是 global / project")
        if scope == "global":
            return ""
        project = self.settings.project_by_id(str(project_id or ""))
        if project is None:
            raise ValueError("项目不存在")
        return str(project["id"])

    def versions(self, entry_id: str) -> list[dict[str, Any]]:
        with self._lock, self._db() as connection:
            rows = connection.execute(
                "SELECT * FROM prompt_versions WHERE entry_id = ? ORDER BY id DESC",
                (entry_id,),
            ).fetchall()
        return [
            {
                "id": row["id"],
                "body": row["body"],
                "description": row["description"],
                "hash": row["content_hash"],
                "note": row["note"],
                "createdAt": row["created_at"],
            }
            for row in rows
        ]

    def restore(self, entry_id: str, version_id: int) -> dict[str, Any]:
        with self._lock, self._db() as connection:
            row = connection.execute(
                "SELECT * FROM prompt_versions WHERE id = ? AND entry_id = ?",
                (version_id, entry_id),
            ).fetchone()
            if row is None:
                raise ValueError("Prompt 版本不存在")
            connection.execute(
                """
                UPDATE prompt_entries SET body = ?, description = ?,
                    variables = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    row["body"],
                    row["description"],
                    json.dumps(variables_of(row["body"]), ensure_ascii=False),
                    _now(),
                    entry_id,
                ),
            )
            self._insert_version(
                connection,
                entry_id,
                row["body"],
                row["description"],
                f"restore #{version_id}",
            )
        return self.get(entry_id) or {}

    # --------------------------------------------------------------- helpers
    def _validate(
        self, payload: dict[str, Any], *, update: bool = False
    ) -> tuple[str, str, str, str, str, str, str, str, dict[str, Any]]:
        scope = str(payload.get("scope") or "global").lower()
        if scope not in {"global", "project"}:
            raise ValueError("作用域只能是 global / project")
        project_id = str(payload.get("projectId") or "").strip()
        if scope == "project":
            project = self.settings.project_by_id(project_id)
            if project is None:
                raise ValueError("项目不存在")
            project_id = project["id"]
        else:
            project_id = ""

        kind = str(payload.get("kind") or "snippet").lower()
        if kind not in KINDS:
            raise ValueError("类型只能是 snippet / command")
        body = str(payload.get("body") or "").strip()
        if not body:
            raise ValueError("Prompt 正文不能为空")
        title = str(payload.get("title") or "").strip()
        if not title:
            raise ValueError("标题不能为空")
        description = str(payload.get("description") or "").strip()
        tags = str(payload.get("tags") or "").strip()

        command_id = ""
        if kind == "command":
            command_id = validate_command_id(str(payload.get("commandId") or ""))
        meta = payload.get("meta")
        if not isinstance(meta, dict):
            meta = {}
        meta = {
            "agent": str(meta.get("agent") or "").strip(),
            "model": str(meta.get("model") or "").strip(),
            "subagent": bool(meta.get("subagent")),
        }
        return (
            scope,
            project_id,
            kind,
            command_id,
            title,
            description,
            body,
            tags,
            meta,
        )

    @staticmethod
    def _insert_version(
        connection: sqlite3.Connection,
        entry_id: str,
        body: str,
        description: str,
        note: str,
    ) -> None:
        connection.execute(
            """
            INSERT INTO prompt_versions
                (entry_id, body, description, content_hash, note, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (entry_id, body, description, _hash(body), note, _now()),
        )

    @staticmethod
    def _summary(row: sqlite3.Row) -> dict[str, Any]:
        body = row["body"] or ""
        return {
            "id": row["id"],
            "projectId": row["project_id"],
            "scope": row["scope"],
            "kind": row["kind"],
            "commandId": row["command_id"],
            "title": row["title"],
            "description": row["description"],
            "tags": row["tags"],
            "variables": _json(row["variables"]) or [],
            "tokens": estimate_tokens(body),
            "updatedAt": row["updated_at"],
            "createdAt": row["created_at"],
        }

    @classmethod
    def _detail(cls, row: sqlite3.Row) -> dict[str, Any]:
        detail = cls._summary(row)
        detail["body"] = row["body"] or ""
        detail["meta"] = _json(row["meta_json"]) or {}
        detail["markdown"] = (
            render_command(detail) if detail["kind"] == "command" else detail["body"]
        )
        return detail
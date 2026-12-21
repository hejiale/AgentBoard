"""Local knowledge base built from AgentBoard's test-execution audit tables.

Raw logs stay in ``test_runs`` / ``test_run_events``.  The knowledge base keeps
distilled case cards, run cards, annotations and normalized error signatures,
indexed with SQLite FTS5 so the UI (and later the KB MCP server) can search
them with citations back to the original run and step.
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import threading
import time
import uuid
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator
from urllib.parse import urlsplit

from agentboard.config import Settings

STATUS_LABELS = {
    "running": "执行中",
    "passed": "通过",
    "failed": "失败",
    "error": "异常",
    "cancelled": "已停止",
}

ANNOTATION_LABELS = {
    "root_cause": "根因",
    "fix": "修复",
    "note": "备注",
}

ERROR_STATUSES = {"open", "known", "fixed"}

_JWT_RE = re.compile(r"eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}")
_URL_RE = re.compile(r"https?://[^\s)\]\"'<>]+")
_UUID_RE = re.compile(
    r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b"
)
_HEX_RE = re.compile(r"\b[0-9a-fA-F]{16,}\b")
_BIG_NUMBER_RE = re.compile(r"\b\d{4,}\b")
_SELECTOR_RE = re.compile(r"(?:text|css|role|label|placeholder)=([^\n]+)")
_STEP_LINE_RE = re.compile(r"^\d+\. \[[^\]]+\] \S+ ")
_SIGN_PATH_RE = re.compile(r"signStr\s+(/[^\s{]+)")
_URL_RE_FOR_KB = re.compile(r"https?://[^\s\"'<>]+", re.IGNORECASE)

_SECRET_PATTERNS = [
    (_JWT_RE, "<jwt>"),
    (
        re.compile(r"(?i)(authorization\s*[:=]\s*)(?:bearer\s+)?[A-Za-z0-9._~+/=-]{8,}"),
        r"\1<redacted>",
    ),
    (
        re.compile(
            r"(?i)([\"']?(?:password|passwd|pwd|token|access_token|refresh_token|"
            r"secret|signStr|sign_str|api[_-]?key)[\"']?\s*[:=]\s*[\"']?)"
            r"([^\"'\s,;}]{3,})"
        ),
        r"\1<redacted>",
    ),
    (re.compile(r"(?i)\b(signStr|sign_str)\b\s+\S+"), r"\1 <redacted>"),
    (re.compile(r"(?i)(cookie\s*[:=]\s*)[^\n]+"), r"\1<redacted>"),
]


def redact_secrets(value: Any) -> str:
    """Remove common credentials from a log line before it enters the KB."""

    text = str(value or "")
    for pattern, replacement in _SECRET_PATTERNS:
        text = pattern.sub(replacement, text)
    return text


def normalize_signature(value: Any) -> str:
    """Collapse volatile values so repeats share one error signature."""

    text = redact_secrets(value)
    text = _URL_RE.sub("<url>", text)
    text = _UUID_RE.sub("<uuid>", text)
    text = _HEX_RE.sub("<hex>", text)
    text = _BIG_NUMBER_RE.sub("<n>", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:500]


def estimate_tokens(text: str) -> int:
    cjk = sum(1 for char in text if "\u4e00" <= char <= "\u9fff")
    words = len(re.findall(r"[A-Za-z0-9_]+", text))
    return max(1, cjk + words)


def _sha1(value: str) -> str:
    return hashlib.sha1(value.encode("utf-8")).hexdigest()


def _signature_hash(kind: str, level: str, normalized: str) -> str:
    return hashlib.sha1(f"{kind}|{level}|{normalized}".encode("utf-8")).hexdigest()[:16]


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _selector_of(raw: str) -> str:
    match = _SELECTOR_RE.search(raw or "")
    if not match:
        return ""
    return match.group(1).strip()[:160]


class KnowledgeStore:
    """SQLite-backed knowledge base derived from test-case audit data."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.path = settings.db_path
        self._lock = threading.RLock()
        self.fts_tokenizer = "trigram"
        self._init_db()

    # ------------------------------------------------------------- connection
    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=15)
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
                CREATE TABLE IF NOT EXISTS kb_meta (
                    key   TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS kb_collections (
                    id          TEXT PRIMARY KEY,
                    project_id  TEXT NOT NULL DEFAULT '',
                    kind        TEXT NOT NULL DEFAULT 'test_runs',
                    name        TEXT NOT NULL,
                    description TEXT NOT NULL DEFAULT '',
                    created_at  TEXT NOT NULL,
                    updated_at  TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS kb_documents (
                    id            TEXT PRIMARY KEY,
                    collection_id TEXT NOT NULL,
                    project_id    TEXT NOT NULL DEFAULT '',
                    source_type   TEXT NOT NULL,
                    source_ref    TEXT NOT NULL DEFAULT '',
                    title         TEXT NOT NULL,
                    content       TEXT NOT NULL,
                    content_hash  TEXT NOT NULL,
                    status        TEXT NOT NULL DEFAULT '',
                    page_url      TEXT NOT NULL DEFAULT '',
                    metadata      TEXT NOT NULL DEFAULT '{}',
                    created_at    TEXT NOT NULL,
                    updated_at    TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_kb_documents_project
                    ON kb_documents(project_id, source_type, updated_at DESC);
                CREATE TABLE IF NOT EXISTS kb_chunks (
                    id          INTEGER PRIMARY KEY AUTOINCREMENT,
                    document_id TEXT NOT NULL,
                    ordinal     INTEGER NOT NULL,
                    heading     TEXT NOT NULL DEFAULT '',
                    line_start  INTEGER NOT NULL DEFAULT 1,
                    line_end    INTEGER NOT NULL DEFAULT 1,
                    text        TEXT NOT NULL,
                    tokens      INTEGER NOT NULL DEFAULT 0,
                    run_id      TEXT NOT NULL DEFAULT '',
                    step_index  INTEGER,
                    step_action TEXT NOT NULL DEFAULT ''
                );
                CREATE INDEX IF NOT EXISTS idx_kb_chunks_document
                    ON kb_chunks(document_id, ordinal);
                CREATE TABLE IF NOT EXISTS kb_error_signatures (
                    id              INTEGER PRIMARY KEY AUTOINCREMENT,
                    project_id      TEXT NOT NULL,
                    signature_hash  TEXT NOT NULL,
                    kind            TEXT NOT NULL,
                    level           TEXT NOT NULL DEFAULT 'error',
                    normalized_text TEXT NOT NULL,
                    sample_text     TEXT NOT NULL DEFAULT '',
                    action          TEXT NOT NULL DEFAULT '',
                    selector        TEXT NOT NULL DEFAULT '',
                    page_url        TEXT NOT NULL DEFAULT '',
                    status          TEXT NOT NULL DEFAULT 'open',
                    root_cause      TEXT NOT NULL DEFAULT '',
                    fix             TEXT NOT NULL DEFAULT '',
                    verified_run_id TEXT,
                    created_at      TEXT NOT NULL,
                    updated_at      TEXT NOT NULL,
                    UNIQUE(project_id, signature_hash)
                );
                CREATE TABLE IF NOT EXISTS kb_run_signatures (
                    run_id           TEXT NOT NULL,
                    project_id       TEXT NOT NULL,
                    signature_hash   TEXT NOT NULL,
                    occurrence_count INTEGER NOT NULL DEFAULT 1,
                    last_seen_at     TEXT NOT NULL,
                    PRIMARY KEY(run_id, signature_hash)
                );
                CREATE TABLE IF NOT EXISTS kb_annotations (
                    id         TEXT PRIMARY KEY,
                    run_id     TEXT NOT NULL,
                    project_id TEXT NOT NULL,
                    kind       TEXT NOT NULL,
                    author     TEXT NOT NULL DEFAULT 'human',
                    content    TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_kb_annotations_run
                    ON kb_annotations(run_id, created_at);
                """
            )
            self._create_fts(connection)
            self._stamp_meta(connection, "fts_tokenizer", self.fts_tokenizer)

    def _create_fts(self, connection: sqlite3.Connection) -> None:
        row = connection.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='kb_chunks_fts'"
        ).fetchone()
        if row is not None:
            sql = str(row["sql"] or "").lower()
            self.fts_tokenizer = "trigram" if "trigram" in sql else "unicode61"
        else:
            try:
                connection.execute(
                    "CREATE VIRTUAL TABLE kb_chunks_fts USING fts5("
                    "text, content='kb_chunks', content_rowid='id', tokenize='trigram')"
                )
                self.fts_tokenizer = "trigram"
            except sqlite3.OperationalError:
                connection.execute(
                    "CREATE VIRTUAL TABLE kb_chunks_fts USING fts5("
                    "text, content='kb_chunks', content_rowid='id', tokenize='unicode61')"
                )
                self.fts_tokenizer = "unicode61"

        connection.executescript(
            """
            CREATE TRIGGER IF NOT EXISTS kb_chunks_ai AFTER INSERT ON kb_chunks BEGIN
                INSERT INTO kb_chunks_fts(rowid, text) VALUES (new.id, new.text);
            END;
            CREATE TRIGGER IF NOT EXISTS kb_chunks_ad AFTER DELETE ON kb_chunks BEGIN
                INSERT INTO kb_chunks_fts(kb_chunks_fts, rowid, text)
                VALUES ('delete', old.id, old.text);
            END;
            CREATE TRIGGER IF NOT EXISTS kb_chunks_au AFTER UPDATE ON kb_chunks BEGIN
                INSERT INTO kb_chunks_fts(kb_chunks_fts, rowid, text)
                VALUES ('delete', old.id, old.text);
                INSERT INTO kb_chunks_fts(rowid, text) VALUES (new.id, new.text);
            END;
            """
        )
        try:
            chunks = connection.execute("SELECT COUNT(*) FROM kb_chunks").fetchone()[0]
            indexed = connection.execute("SELECT COUNT(*) FROM kb_chunks_fts").fetchone()[0]
            if chunks != indexed:
                connection.execute(
                    "INSERT INTO kb_chunks_fts(kb_chunks_fts) VALUES ('rebuild')"
                )
        except sqlite3.OperationalError:
            pass

    def _stamp_meta(self, connection: sqlite3.Connection, key: str, value: str) -> None:
        connection.execute(
            "INSERT INTO kb_meta(key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )

    def _meta(self, key: str) -> str:
        with self._lock, self._db() as connection:
            row = connection.execute(
                "SELECT value FROM kb_meta WHERE key = ?", (key,)
            ).fetchone()
        return str(row["value"]) if row else ""

    # ------------------------------------------------------------ collections
    def _collection_id(self, project_id: str) -> str:
        return f"col-{project_id or 'global'}"

    def ensure_collection(self, project_id: str) -> str:
        collection_id = self._collection_id(project_id)
        project = self.settings.project_by_id(project_id) if project_id else None
        project_name = project["name"] if project else (project_id or "全局")
        name = f"{project_name} · 执行经验"
        now = _now()
        with self._lock, self._db() as connection:
            connection.execute(
                """
                INSERT INTO kb_collections
                    (id, project_id, kind, name, description, created_at, updated_at)
                VALUES (?, ?, 'test_runs', ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    name = excluded.name,
                    description = excluded.description,
                    updated_at = excluded.updated_at
                """,
                (
                    collection_id,
                    project_id or "",
                    name,
                    "测试用例、执行记录与错误签名自动汇入；可被 Agent 检索。",
                    now,
                    now,
                ),
            )
        return collection_id

    def list_collections(self) -> list[dict[str, Any]]:
        with self._lock, self._db() as connection:
            rows = connection.execute(
                """
                SELECT c.*,
                    (SELECT COUNT(*) FROM kb_documents d
                     WHERE d.collection_id = c.id) AS document_count,
                    (SELECT COUNT(*) FROM kb_chunks ch
                     JOIN kb_documents d ON d.id = ch.document_id
                     WHERE d.collection_id = c.id) AS chunk_count
                FROM kb_collections c
                ORDER BY c.updated_at DESC
                """
            ).fetchall()
        return [
            {
                "id": row["id"],
                "projectId": row["project_id"],
                "kind": row["kind"],
                "name": row["name"],
                "description": row["description"],
                "documents": row["document_count"],
                "chunks": row["chunk_count"],
                "updatedAt": row["updated_at"],
            }
            for row in rows
        ]

    # --------------------------------------------------------------- indexing
    def sync(self, project_id: str | None = None, full: bool = False) -> dict[str, Any]:
        """Backfill / refresh the KB from the existing audit tables."""

        started = time.perf_counter()
        with self._lock, self._db() as connection:
            case_sql = "SELECT id, project_id FROM test_cases"
            run_sql = "SELECT id, project_id FROM test_runs"
            params: tuple[Any, ...] = ()
            if project_id:
                case_sql += " WHERE project_id = ?"
                run_sql += " WHERE project_id = ?"
                params = (project_id,)
            cases = connection.execute(case_sql, params).fetchall()
            runs = connection.execute(run_sql, params).fetchall()
            annotation_sql = "SELECT id, project_id FROM kb_annotations"
            if project_id:
                annotation_sql += " WHERE project_id = ?"
            annotations = connection.execute(annotation_sql, params).fetchall()

        if full:
            self._clear_scope(project_id)

        indexed = 0
        skipped = 0
        failed = 0
        errors: list[str] = []

        for row in cases:
            try:
                result = self.index_case(str(row["id"]))
                indexed += int(result == "indexed")
                skipped += int(result == "skipped")
            except Exception as exc:  # noqa: BLE001 - one bad case must not stop sync
                failed += 1
                errors.append(f"case {row['id']}: {exc}")

        for row in runs:
            try:
                result = self.index_run(str(row["id"]))
                indexed += int(result == "indexed")
                skipped += int(result == "skipped")
            except Exception as exc:  # noqa: BLE001
                failed += 1
                errors.append(f"run {row['id']}: {exc}")

        for row in annotations:
            try:
                result = self.index_annotation(str(row["id"]))
                indexed += int(result == "indexed")
                skipped += int(result == "skipped")
            except Exception as exc:  # noqa: BLE001
                failed += 1
                errors.append(f"annotation {row['id']}: {exc}")

        now = _now()
        with self._lock, self._db() as connection:
            self._stamp_meta(connection, "last_sync_at", now)
        return {
            "ok": failed == 0,
            "full": full,
            "projectId": project_id or "",
            "indexed": indexed,
            "skipped": skipped,
            "failed": failed,
            "errors": errors[:20],
            "durationMs": int((time.perf_counter() - started) * 1000),
            "syncedAt": now,
            "stats": self.stats(project_id),
        }

    def _clear_scope(self, project_id: str | None) -> None:
        with self._lock, self._db() as connection:
            if project_id:
                connection.execute(
                    "DELETE FROM kb_chunks WHERE document_id IN "
                    "(SELECT id FROM kb_documents WHERE project_id = ?)",
                    (project_id,),
                )
                connection.execute(
                    "DELETE FROM kb_documents WHERE project_id = ?", (project_id,)
                )
                connection.execute(
                    "DELETE FROM kb_run_signatures WHERE project_id = ?", (project_id,)
                )
                # Human edits (status / root cause / fix) on error signatures
                # survive a full rebuild; orphaned signatures are filtered out
                # by the occurrence join until they are seen again.
            else:
                connection.execute("DELETE FROM kb_chunks")
                connection.execute("DELETE FROM kb_documents")
                connection.execute("DELETE FROM kb_run_signatures")

    def index_case(self, case_id: str) -> str:
        with self._lock, self._db() as connection:
            row = connection.execute(
                "SELECT * FROM test_cases WHERE id = ?", (case_id,)
            ).fetchone()
        doc_id = f"case:{case_id}"
        if row is None:
            self._delete_document(doc_id)
            return "deleted"

        content = self._case_content(row)
        collection_id = self.ensure_collection(str(row["project_id"]))
        return self._upsert_document(
            doc_id=doc_id,
            collection_id=collection_id,
            project_id=str(row["project_id"]),
            source_type="test_case",
            source_ref=case_id,
            title=f"测试用例：{row['name']}",
            content=content,
            status="",
            page_url=str(row["url"] or ""),
            metadata={"caseId": case_id},
        )

    def index_run(self, run_id: str) -> str:
        bundle = self._run_bundle(run_id)
        if bundle is None:
            self._delete_document(f"run:{run_id}")
            return "deleted"

        run = bundle["run"]
        case = bundle["case"]
        try:
            self.index_case(str(run["case_id"]))
        except Exception:  # noqa: BLE001 - a broken case card must not block the run
            pass

        content = self._run_content(bundle)
        collection_id = self.ensure_collection(str(run["project_id"]))
        result = self._upsert_document(
            doc_id=f"run:{run_id}",
            collection_id=collection_id,
            project_id=str(run["project_id"]),
            source_type="test_run",
            source_ref=run_id,
            title=self._run_title(run, case),
            content=content,
            status=str(run["status"] or ""),
            page_url=str(run["page_url"] or ""),
            metadata={
                "runId": run_id,
                "caseId": run["case_id"],
                "caseName": case["name"] if case else "",
                "durationMs": run["duration_ms"],
                "httpStatus": run["http_status"],
            },
            run_id=run_id,
        )
        self._write_signatures(bundle)
        return result

    def auto_verify_case(self, case_id: str, run_id: str) -> int:
        """Mark earlier error signatures as fixed when the same case passes.

        Only signatures from older failed runs of this case are considered,
        and signatures reproduced by the passing run are left untouched.
        """
        with self._lock, self._db() as connection:
            run = connection.execute(
                "SELECT * FROM test_runs WHERE id = ?", (run_id,)
            ).fetchone()
            if run is None or run["status"] != "passed":
                return 0
            rows = connection.execute(
                """
                SELECT DISTINCT rs.signature_hash
                FROM kb_run_signatures rs
                JOIN test_runs r ON r.id = rs.run_id
                JOIN kb_error_signatures s
                  ON s.project_id = rs.project_id
                 AND s.signature_hash = rs.signature_hash
                WHERE r.case_id = ?
                  AND r.status IN ('failed', 'error', 'cancelled')
                  AND r.started_at < ?
                  AND s.status IN ('open', 'known')
                  AND (
                    s.kind IN ('step', 'http', 'pageerror')
                    OR (s.kind = 'console' AND s.level = 'error')
                  )
                  AND rs.signature_hash NOT IN (
                    SELECT signature_hash FROM kb_run_signatures
                    WHERE run_id = ?
                  )
                """,
                (case_id, run["started_at"], run_id),
            ).fetchall()
            hashes = [str(row["signature_hash"]) for row in rows]
            if not hashes:
                return 0
            placeholders = ",".join("?" for _ in hashes)
            cursor = connection.execute(
                f"""
                UPDATE kb_error_signatures SET
                    status = 'fixed', verified_run_id = ?, updated_at = ?
                WHERE project_id = ? AND status IN ('open', 'known')
                  AND signature_hash IN ({placeholders})
                """,
                (run_id, _now(), run["project_id"], *hashes),
            )
            return cursor.rowcount

    def _run_bundle(self, run_id: str) -> dict[str, Any] | None:
        with self._lock, self._db() as connection:
            run = connection.execute(
                "SELECT * FROM test_runs WHERE id = ?", (run_id,)
            ).fetchone()
            if run is None:
                return None
            case = connection.execute(
                "SELECT * FROM test_cases WHERE id = ?", (run["case_id"],)
            ).fetchone()
            steps = connection.execute(
                "SELECT * FROM test_run_steps WHERE run_id = ? "
                "ORDER BY step_index, id",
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
        return {
            "run": run,
            "case": case,
            "steps": steps,
            "events": events,
            "artifacts": artifacts,
        }

    def _upsert_document(
        self,
        *,
        doc_id: str,
        collection_id: str,
        project_id: str,
        source_type: str,
        source_ref: str,
        title: str,
        content: str,
        status: str,
        page_url: str,
        metadata: dict[str, Any],
        run_id: str = "",
    ) -> str:
        clean = redact_secrets(content)
        content_hash = _sha1(clean)
        now = _now()
        with self._lock, self._db() as connection:
            existing = connection.execute(
                "SELECT content_hash FROM kb_documents WHERE id = ?", (doc_id,)
            ).fetchone()
            if existing is not None and existing["content_hash"] == content_hash:
                return "skipped"

            connection.execute(
                "DELETE FROM kb_chunks WHERE document_id = ?", (doc_id,)
            )
            connection.execute(
                """
                INSERT INTO kb_documents (
                    id, collection_id, project_id, source_type, source_ref,
                    title, content, content_hash, status, page_url, metadata,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    collection_id = excluded.collection_id,
                    project_id = excluded.project_id,
                    source_type = excluded.source_type,
                    source_ref = excluded.source_ref,
                    title = excluded.title,
                    content = excluded.content,
                    content_hash = excluded.content_hash,
                    status = excluded.status,
                    page_url = excluded.page_url,
                    metadata = excluded.metadata,
                    updated_at = excluded.updated_at
                """,
                (
                    doc_id,
                    collection_id,
                    project_id,
                    source_type,
                    source_ref,
                    title,
                    clean,
                    content_hash,
                    status,
                    redact_secrets(page_url),
                    json.dumps(metadata, ensure_ascii=False),
                    now,
                    now,
                ),
            )
            chunks = self._chunk_sections(clean)
            for chunk in chunks:
                step_index, step_action = self._first_step(chunk["text"])
                if step_index is not None:
                    chunk["step_index"] = step_index
                    chunk["step_action"] = step_action
            connection.executemany(
                """
                INSERT INTO kb_chunks (
                    document_id, ordinal, heading, line_start, line_end,
                    text, tokens, run_id, step_index, step_action
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        doc_id,
                        ordinal,
                        chunk["heading"],
                        chunk["line_start"],
                        chunk["line_end"],
                        chunk["text"],
                        estimate_tokens(chunk["text"]),
                        run_id,
                        chunk.get("step_index"),
                        chunk.get("step_action", ""),
                    )
                    for ordinal, chunk in enumerate(chunks)
                ],
            )
        return "indexed"

    def _delete_document(self, doc_id: str) -> None:
        with self._lock, self._db() as connection:
            connection.execute("DELETE FROM kb_chunks WHERE document_id = ?", (doc_id,))
            connection.execute("DELETE FROM kb_documents WHERE id = ?", (doc_id,))

    def delete_case(self, case_id: str) -> None:
        self._delete_document(f"case:{case_id}")

    # --------------------------------------------------------------- content
    def _case_content(self, row: sqlite3.Row) -> str:
        project = self.settings.project_by_id(str(row["project_id"]))
        project_name = project["name"] if project else str(row["project_id"])
        return "\n".join(
            [
                f"# 测试用例：{row['name']}",
                f"- 项目：{project_name}（{row['project_id']}）",
                f"- 页面：{row['url']}",
                f"- 账号：{row['username'] or '未设置'}",
                f"- 更新时间：{row['updated_at']}",
                "",
                "## 描述",
                row["description"] or "（未填写）",
                "",
                "## 步骤 DSL",
                row["steps"] or "（未填写）",
            ]
        )

    def _run_title(self, run: sqlite3.Row, case: sqlite3.Row | None) -> str:
        case_name = case["name"] if case else str(run["case_id"])
        return f"{STATUS_LABELS.get(str(run['status']), run['status'])}：{case_name}"

    def _run_content(self, bundle: dict[str, Any]) -> str:
        run = bundle["run"]
        case = bundle["case"]
        steps = bundle["steps"]
        artifacts = bundle["artifacts"]
        signals = self._aggregate_events(bundle["events"])

        project = self.settings.project_by_id(str(run["project_id"]))
        project_name = project["name"] if project else str(run["project_id"])
        status = str(run["status"] or "")
        case_name = case["name"] if case else str(run["case_id"])

        lines = [
            f"# {STATUS_LABELS.get(status, status)}：{case_name}",
            f"- 项目：{project_name}（{run['project_id']}）",
            f"- 用例：{case_name}（{run['case_id']}）",
            f"- 执行：{run['id']}",
            f"- 状态：{status}",
            f"- 开始：{run['started_at']}",
            f"- 耗时：{run['duration_ms'] or 0} ms",
        ]
        if run["page_url"]:
            lines.append(f"- 页面：{run['page_url']}")
        if run["page_title"]:
            lines.append(f"- 页面标题：{run['page_title']}")
        if run["http_status"] is not None:
            lines.append(f"- 页面 HTTP：{run['http_status']}")
        lines.append(f"- 登录：{'成功' if run['login_ok'] else '未确认'}")
        if run["login_message"]:
            lines.append(f"- 登录信息：{run['login_message']}")
        if run["error"]:
            lines.extend(["", "## 失败摘要", redact_secrets(run["error"])])

        lines.extend(["", "## 执行步骤"])
        if not steps:
            lines.append("（没有步骤记录）")
        for step in steps:
            marker = "FAILED" if step["status"] == "failed" else step["status"]
            lines.append(
                f"{step['step_index']}. [{marker}] {step['action']} "
                f"{step['raw']}（{step['duration_ms']} ms）"
            )
            if step["error"]:
                lines.append(f"   错误：{redact_secrets(step['error'])}")

        lines.extend(["", "## 请求接口"])
        request_paths = self._request_paths(bundle["events"])
        if not request_paths:
            lines.append("（没有请求路径记录）")
        for path, count in request_paths:
            lines.append(f"- {path}（{count} 次）")

        lines.extend(["", "## 异常信号"])
        if not signals:
            lines.append("（没有 console error / pageerror / 失败请求）")
        for signal in signals:
            lines.append(
                f"- [{signal['kind']}/{signal['level']}] {signal['normalized']}"
                f"（{signal['count']} 次）"
            )
            if signal["url"]:
                lines.append(f"  来源：{signal['url']}")
            if signal["sample"] and signal["sample"] != signal["normalized"]:
                lines.append(f"  样例：{signal['sample']}")

        lines.extend(["", "## 截图与产物"])
        if not artifacts:
            lines.append("（没有截图）")
        for artifact in artifacts:
            lines.append(
                f"- {Path(artifact['path']).name}（{artifact['bytes']} bytes，"
                f"{artifact['kind']}）"
            )
        return "\n".join(lines)

    @staticmethod
    def _request_paths(events: list[sqlite3.Row]) -> list[tuple[str, int]]:
        counts: dict[str, int] = {}
        for event in events:
            text = str(event["text"] or "")
            candidates: list[str] = []
            candidates.extend(_SIGN_PATH_RE.findall(text))
            for url in _URL_RE_FOR_KB.findall(text):
                try:
                    path = urlsplit(url).path
                except ValueError:
                    path = ""
                if path:
                    candidates.append(path)
            for path in candidates:
                value = path.split("?", 1)[0]
                for prefix in ("/bw-api", "/api"):
                    if value.startswith(prefix + "/"):
                        value = value[len(prefix) :]
                        break
                if not value or value == "/" or len(value) > 300:
                    continue
                counts[value] = counts.get(value, 0) + 1
        return sorted(counts.items(), key=lambda item: (-item[1], item[0]))[:40]

    def _aggregate_events(self, events: list[sqlite3.Row]) -> list[dict[str, Any]]:
        groups: dict[tuple[str, str, str], dict[str, Any]] = {}
        for event in events:
            kind = str(event["kind"] or "")
            level = str(event["level"] or "")
            status = event["status"]
            if kind == "console" and level not in {"error", "warning"}:
                continue
            if kind == "http" and (status is None or int(status) < 400):
                continue
            if kind not in {"console", "pageerror", "http", "requestfailed"}:
                continue
            sample = redact_secrets(event["text"])
            normalized = normalize_signature(sample)
            key = (kind, level, normalized)
            group = groups.get(key)
            if group is None:
                group = {
                    "kind": kind,
                    "level": level,
                    "normalized": normalized,
                    "sample": sample[:500],
                    "count": 0,
                    "url": redact_secrets(event["url"] or ""),
                }
                groups[key] = group
            group["count"] += 1
        return sorted(
            groups.values(), key=lambda item: (-item["count"], item["normalized"])
        )[:20]

    # ------------------------------------------------------------ signatures
    def _write_signatures(self, bundle: dict[str, Any]) -> None:
        run = bundle["run"]
        project_id = str(run["project_id"])
        run_id = str(run["id"])
        page_url = redact_secrets(run["page_url"] or "")
        now = _now()

        grouped: dict[str, dict[str, Any]] = {}

        def add(
            kind: str,
            level: str,
            text: str,
            *,
            action: str = "",
            selector: str = "",
            occurrence: int = 1,
            sample: str = "",
        ) -> None:
            normalized = normalize_signature(text)
            if not normalized:
                return
            signature_hash = _signature_hash(kind, level, normalized)
            entry = grouped.get(signature_hash)
            if entry is None:
                grouped[signature_hash] = {
                    "hash": signature_hash,
                    "kind": kind,
                    "level": level,
                    "normalized": normalized,
                    "sample": redact_secrets(sample or text)[:1000],
                    "action": action,
                    "selector": selector,
                    "count": occurrence,
                }
            else:
                entry["count"] += occurrence
                if not entry["action"] and action:
                    entry["action"] = action
                if not entry["selector"] and selector:
                    entry["selector"] = selector

        for step in bundle["steps"]:
            if step["status"] != "failed":
                continue
            add(
                "step",
                "error",
                f"{step['action']} {step['raw']}: {step['error'] or '步骤失败'}",
                action=str(step["action"] or ""),
                selector=_selector_of(str(step["raw"] or "")),
            )
        for signal in self._aggregate_events(bundle["events"]):
            add(
                signal["kind"],
                signal["level"],
                signal["normalized"],
                occurrence=int(signal["count"]),
                sample=signal["sample"],
            )

        with self._lock, self._db() as connection:
            connection.execute(
                "DELETE FROM kb_run_signatures WHERE run_id = ?", (run_id,)
            )
            for entry in grouped.values():
                connection.execute(
                    """
                    INSERT INTO kb_error_signatures (
                        project_id, signature_hash, kind, level, normalized_text,
                        sample_text, action, selector, page_url, status,
                        created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'open', ?, ?)
                    ON CONFLICT(project_id, signature_hash) DO UPDATE SET
                        sample_text = excluded.sample_text,
                        action = excluded.action,
                        selector = excluded.selector,
                        page_url = excluded.page_url,
                        updated_at = excluded.updated_at,
                        status = CASE
                            WHEN kb_error_signatures.status = 'fixed'
                             AND kb_error_signatures.updated_at < ?
                             AND (
                                kb_error_signatures.verified_run_id IS NULL
                                OR kb_error_signatures.verified_run_id IN (
                                    SELECT id FROM test_runs WHERE started_at < ?
                                )
                             )
                            THEN 'open'
                            ELSE kb_error_signatures.status
                        END,
                        verified_run_id = CASE
                            WHEN kb_error_signatures.status = 'fixed'
                             AND kb_error_signatures.updated_at < ?
                             AND (
                                kb_error_signatures.verified_run_id IS NULL
                                OR kb_error_signatures.verified_run_id IN (
                                    SELECT id FROM test_runs WHERE started_at < ?
                                )
                             )
                            THEN NULL
                            ELSE kb_error_signatures.verified_run_id
                        END
                    """,
                    (
                        project_id,
                        entry["hash"],
                        entry["kind"],
                        entry["level"],
                        entry["normalized"],
                        entry["sample"],
                        entry["action"],
                        entry["selector"],
                        page_url,
                        now,
                        now,
                        str(run["started_at"] or ""),
                        str(run["started_at"] or ""),
                        str(run["started_at"] or ""),
                        str(run["started_at"] or ""),
                    ),
                )
                connection.execute(
                    """
                    INSERT INTO kb_run_signatures (
                        run_id, project_id, signature_hash,
                        occurrence_count, last_seen_at
                    ) VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT(run_id, signature_hash) DO UPDATE SET
                        occurrence_count = excluded.occurrence_count,
                        last_seen_at = excluded.last_seen_at
                    """,
                    (
                        run_id,
                        project_id,
                        entry["hash"],
                        entry["count"],
                        str(run["finished_at"] or run["started_at"] or now),
                    ),
                )

    # ---------------------------------------------------------------- search
    def search(
        self,
        query: str = "",
        *,
        project_id: str | None = None,
        collection_id: str | None = None,
        source_type: str | None = None,
        status: str | None = None,
        step_action: str | None = None,
        run_id: str | None = None,
        limit: int = 20,
    ) -> dict[str, Any]:
        query = (query or "").strip()
        limit = max(1, min(int(limit), 100))
        clauses: list[str] = []
        params: list[Any] = []
        if project_id:
            clauses.append("d.project_id = ?")
            params.append(project_id)
        if collection_id:
            clauses.append("d.collection_id = ?")
            params.append(collection_id)
        if source_type:
            clauses.append("d.source_type = ?")
            params.append(source_type)
        if status:
            clauses.append("d.status = ?")
            params.append(status)
        if step_action:
            clauses.append("c.step_action = ?")
            params.append(step_action)
        if run_id:
            clauses.append("c.run_id = ?")
            params.append(run_id)
        where = (" AND " + " AND ".join(clauses)) if clauses else ""

        rows: list[sqlite3.Row] = []
        rank_by_id: dict[int, float] = {}
        mode = "recent"
        if query and len(query) >= 3:
            mode = "keyword"
            fts_query = '"' + query.replace('"', '""') + '"'
            sql = f"""
                SELECT c.id AS chunk_id, c.document_id, c.ordinal, c.heading,
                       c.line_start, c.line_end, c.text, c.run_id, c.step_index,
                       c.step_action, d.source_type, d.source_ref, d.title,
                       d.project_id, d.status, d.page_url, d.updated_at,
                       bm25(kb_chunks_fts) AS rank
                FROM kb_chunks_fts
                JOIN kb_chunks c ON c.id = kb_chunks_fts.rowid
                JOIN kb_documents d ON d.id = c.document_id
                WHERE kb_chunks_fts MATCH ?{where}
                ORDER BY rank
                LIMIT ?
            """
            try:
                with self._lock, self._db() as connection:
                    rows = connection.execute(
                        sql, [fts_query, *params, limit * 4]
                    ).fetchall()
                rank_by_id = {int(row["chunk_id"]): float(row["rank"]) for row in rows}
            except sqlite3.OperationalError:
                rows = []
        if not rows:
            if query:
                mode = "like"
                like = f"%{query}%"
                sql = f"""
                    SELECT c.id AS chunk_id, c.document_id, c.ordinal, c.heading,
                           c.line_start, c.line_end, c.text, c.run_id, c.step_index,
                           c.step_action, d.source_type, d.source_ref, d.title,
                           d.project_id, d.status, d.page_url, d.updated_at,
                           0.0 AS rank
                    FROM kb_chunks c
                    JOIN kb_documents d ON d.id = c.document_id
                    WHERE c.text LIKE ?{where}
                    ORDER BY d.updated_at DESC, c.ordinal
                    LIMIT ?
                """
                with self._lock, self._db() as connection:
                    rows = connection.execute(
                        sql, [like, *params, limit * 4]
                    ).fetchall()
            else:
                mode = "recent"
                sql = f"""
                    SELECT c.id AS chunk_id, c.document_id, c.ordinal, c.heading,
                           c.line_start, c.line_end, c.text, c.run_id, c.step_index,
                           c.step_action, d.source_type, d.source_ref, d.title,
                           d.project_id, d.status, d.page_url, d.updated_at,
                           0.0 AS rank
                    FROM kb_chunks c
                    JOIN kb_documents d ON d.id = c.document_id
                    WHERE 1 = 1{where}
                    ORDER BY d.updated_at DESC, c.ordinal
                    LIMIT ?
                """
                with self._lock, self._db() as connection:
                    rows = connection.execute(sql, [*params, limit]).fetchall()

        hits: list[dict[str, Any]] = []
        for row in rows:
            rank = rank_by_id.get(int(row["chunk_id"]), float(row["rank"] or 0.0))
            base = 1.0 / (1.0 + abs(rank)) if mode == "keyword" else 0.5
            status_value = str(row["status"] or "")
            boost = 0.0
            if status_value in {"failed", "error"}:
                boost += 0.12
            if row["source_type"] == "annotation":
                boost += 0.2
            if row["source_type"] == "test_run" and status_value in {"failed", "error"}:
                boost += 0.05
            hits.append(
                {
                    "chunkId": row["chunk_id"],
                    "documentId": row["document_id"],
                    "ordinal": row["ordinal"],
                    "heading": row["heading"],
                    "lineStart": row["line_start"],
                    "lineEnd": row["line_end"],
                    "text": row["text"],
                    "snippet": self._snippet(row["text"], query),
                    "sourceType": row["source_type"],
                    "sourceRef": row["source_ref"],
                    "title": row["title"],
                    "projectId": row["project_id"],
                    "status": status_value,
                    "pageUrl": row["page_url"],
                    "runId": row["run_id"],
                    "stepIndex": row["step_index"],
                    "stepAction": row["step_action"],
                    "score": round(base + boost, 4),
                    "citation": (
                        f"run:{row['run_id']}#step-{row['step_index']}"
                        if row["run_id"] and row["step_index"] is not None
                        else f"doc:{row['document_id']}"
                        f"#L{row['line_start']}-L{row['line_end']}"
                    ),
                }
            )
        hits.sort(key=lambda item: (-item["score"], item["title"]))
        return {"query": query, "mode": mode, "count": len(hits[:limit]), "hits": hits[:limit]}

    @staticmethod
    def _snippet(text: str, query: str, width: int = 240) -> str:
        clean = " ".join(str(text or "").split())
        if not query:
            return clean[:width] + ("…" if len(clean) > width else "")
        index = clean.lower().find(query.lower())
        if index < 0:
            return clean[:width] + ("…" if len(clean) > width else "")
        start = max(0, index - 80)
        end = min(len(clean), index + len(query) + 140)
        prefix = "…" if start > 0 else ""
        suffix = "…" if end < len(clean) else ""
        return f"{prefix}{clean[start:end]}{suffix}"

    # ------------------------------------------------------------- read APIs
    def stats(self, project_id: str | None = None) -> dict[str, Any]:
        where = " WHERE project_id = ?" if project_id else ""
        args: tuple[Any, ...] = (project_id,) if project_id else ()
        with self._lock, self._db() as connection:
            documents = connection.execute(
                f"SELECT COUNT(*) FROM kb_documents{where}", args
            ).fetchone()[0]
            chunks = connection.execute(
                "SELECT COUNT(*) FROM kb_chunks c JOIN kb_documents d "
                "ON d.id = c.document_id" + (" WHERE d.project_id = ?" if project_id else ""),
                args,
            ).fetchone()[0]
            runs = connection.execute(
                "SELECT COUNT(*) FROM kb_documents WHERE source_type = 'test_run'"
                + (" AND project_id = ?" if project_id else ""),
                args,
            ).fetchone()[0]
            collections = connection.execute(
                "SELECT COUNT(*) FROM kb_collections"
                + (" WHERE project_id = ?" if project_id else ""),
                args,
            ).fetchone()[0]
            open_errors = connection.execute(
                """
                SELECT COUNT(*) FROM (
                    SELECT s.id
                    FROM kb_error_signatures s
                    JOIN kb_run_signatures rs
                      ON rs.signature_hash = s.signature_hash
                     AND rs.project_id = s.project_id
                    WHERE s.status = 'open'
                      AND (s.level = 'error' OR s.kind = 'step')
                    """ + (" AND s.project_id = ?" if project_id else "") + """
                    GROUP BY s.id
                    HAVING SUM(rs.occurrence_count) > 0
                )
                """,
                args,
            ).fetchone()[0]
            annotations = connection.execute(
                f"SELECT COUNT(*) FROM kb_annotations{where}", args
            ).fetchone()[0]
        return {
            "projectId": project_id or "",
            "collections": collections,
            "documents": documents,
            "chunks": chunks,
            "runs": runs,
            "openErrors": open_errors,
            "annotations": annotations,
            "tokenizer": self.fts_tokenizer,
            "lastSyncAt": self._meta("last_sync_at"),
        }

    def list_documents(
        self,
        project_id: str | None = None,
        source_type: str | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if project_id:
            clauses.append("d.project_id = ?")
            params.append(project_id)
        if source_type:
            clauses.append("d.source_type = ?")
            params.append(source_type)
        where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        params.append(max(1, min(int(limit), 200)))
        with self._lock, self._db() as connection:
            rows = connection.execute(
                f"""
                SELECT d.*,
                    (SELECT COUNT(*) FROM kb_chunks c
                     WHERE c.document_id = d.id) AS chunk_count
                FROM kb_documents d{where}
                ORDER BY d.updated_at DESC
                LIMIT ?
                """,
                params,
            ).fetchall()
        return [self._document_summary(row) for row in rows]

    def get_document(self, doc_id: str) -> dict[str, Any] | None:
        with self._lock, self._db() as connection:
            row = connection.execute(
                """
                SELECT d.*,
                    (SELECT COUNT(*) FROM kb_chunks c
                     WHERE c.document_id = d.id) AS chunk_count
                FROM kb_documents d
                WHERE d.id = ?
                """,
                (doc_id,),
            ).fetchone()
            if row is None:
                return None
            chunks = connection.execute(
                "SELECT * FROM kb_chunks WHERE document_id = ? ORDER BY ordinal",
                (doc_id,),
            ).fetchall()
            annotations = connection.execute(
                "SELECT * FROM kb_annotations WHERE run_id = ? ORDER BY created_at",
                (row["source_ref"],),
            ).fetchall()
        detail = self._document_summary(row)
        detail["content"] = row["content"]
        detail["metadata"] = self._json(row["metadata"])
        detail["chunks"] = [
            {
                "id": chunk["id"],
                "ordinal": chunk["ordinal"],
                "heading": chunk["heading"],
                "lineStart": chunk["line_start"],
                "lineEnd": chunk["line_end"],
                "text": chunk["text"],
                "tokens": chunk["tokens"],
            }
            for chunk in chunks
        ]
        detail["annotations"] = [self._annotation_row(item) for item in annotations]
        return detail

    def _document_summary(self, row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"],
            "collectionId": row["collection_id"],
            "projectId": row["project_id"],
            "sourceType": row["source_type"],
            "sourceRef": row["source_ref"],
            "title": row["title"],
            "status": row["status"],
            "pageUrl": row["page_url"],
            "chunkCount": row["chunk_count"] if "chunk_count" in row.keys() else 0,
            "updatedAt": row["updated_at"],
        }

    # --------------------------------------------------------------- errors
    def list_errors(
        self,
        *,
        project_id: str | None = None,
        status: str | None = None,
        kind: str | None = None,
        keyword: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if project_id:
            clauses.append("s.project_id = ?")
            params.append(project_id)
        if status:
            clauses.append("s.status = ?")
            params.append(status)
        if kind:
            clauses.append("s.kind = ?")
            params.append(kind)
        if keyword:
            like = f"%{keyword.strip()}%"
            clauses.append(
                "(s.normalized_text LIKE ? OR s.sample_text LIKE ? OR s.action LIKE ?)"
            )
            params.extend([like, like, like])
        where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        params.append(max(1, min(int(limit), 300)))
        with self._lock, self._db() as connection:
            rows = connection.execute(
                f"""
                SELECT s.*,
                    COALESCE(SUM(rs.occurrence_count), 0) AS occurrences,
                    COUNT(DISTINCT rs.run_id) AS run_count,
                    MAX(rs.last_seen_at) AS last_seen_at
                FROM kb_error_signatures s
                LEFT JOIN kb_run_signatures rs
                  ON rs.signature_hash = s.signature_hash
                 AND rs.project_id = s.project_id
                {where}
                GROUP BY s.id
                HAVING occurrences > 0
                ORDER BY
                    CASE WHEN s.level = 'error' OR s.kind = 'step' THEN 0 ELSE 1 END,
                    occurrences DESC,
                    last_seen_at DESC
                LIMIT ?
                """,
                params,
            ).fetchall()
        return [
            {
                "id": row["id"],
                "projectId": row["project_id"],
                "signature": row["signature_hash"],
                "kind": row["kind"],
                "level": row["level"],
                "text": row["normalized_text"],
                "sample": row["sample_text"],
                "action": row["action"],
                "selector": row["selector"],
                "pageUrl": row["page_url"],
                "status": row["status"],
                "rootCause": row["root_cause"],
                "fix": row["fix"],
                "verifiedRunId": row["verified_run_id"],
                "occurrences": row["occurrences"],
                "runCount": row["run_count"],
                "lastSeenAt": row["last_seen_at"],
            }
            for row in rows
        ]

    def update_error(
        self,
        signature_id: int,
        *,
        status: str | None = None,
        root_cause: str | None = None,
        fix: str | None = None,
        verified_run_id: str | None = None,
    ) -> dict[str, Any]:
        if status is not None and status not in ERROR_STATUSES:
            raise ValueError("错误状态只能是 open / known / fixed")
        with self._lock, self._db() as connection:
            row = connection.execute(
                "SELECT * FROM kb_error_signatures WHERE id = ?", (signature_id,)
            ).fetchone()
            if row is None:
                raise ValueError("错误签名不存在")
            connection.execute(
                """
                UPDATE kb_error_signatures SET
                    status = ?, root_cause = ?, fix = ?,
                    verified_run_id = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    status if status is not None else row["status"],
                    root_cause if root_cause is not None else row["root_cause"],
                    fix if fix is not None else row["fix"],
                    (
                        verified_run_id
                        if verified_run_id is not None
                        else row["verified_run_id"]
                    ),
                    _now(),
                    signature_id,
                ),
            )
            updated = connection.execute(
                "SELECT * FROM kb_error_signatures WHERE id = ?", (signature_id,)
            ).fetchone()
        return {
            "id": updated["id"],
            "status": updated["status"],
            "rootCause": updated["root_cause"],
            "fix": updated["fix"],
            "verifiedRunId": updated["verified_run_id"],
            "updatedAt": updated["updated_at"],
        }

    # ------------------------------------------------------------- annotations
    def add_annotation(
        self,
        run_id: str,
        kind: str,
        content: str,
        author: str = "human",
    ) -> dict[str, Any]:
        if kind not in ANNOTATION_LABELS:
            raise ValueError("备注类型只能是 root_cause / fix / note")
        run_id = str(run_id or "").strip()
        if run_id.startswith("run:"):
            run_id = run_id[4:]
        run_id = run_id.split("#", 1)[0].strip()
        if not run_id:
            raise ValueError("执行记录不存在")
        content = (content or "").strip()
        if not content:
            raise ValueError("备注内容不能为空")
        with self._lock, self._db() as connection:
            run = connection.execute(
                "SELECT * FROM test_runs WHERE id = ?", (run_id,)
            ).fetchone()
            if run is None:
                raise ValueError("执行记录不存在")
        project_id = str(run["project_id"])
        annotation_id = f"note-{uuid.uuid4().hex[:12]}"
        now = _now()
        with self._lock, self._db() as connection:
            connection.execute(
                """
                INSERT INTO kb_annotations
                    (id, run_id, project_id, kind, author, content, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (annotation_id, run_id, project_id, kind, author, content, now),
            )
            row = connection.execute(
                "SELECT * FROM kb_annotations WHERE id = ?", (annotation_id,)
            ).fetchone()
        self.index_annotation(annotation_id)
        return self._annotation_row(row)

    def index_annotation(self, annotation_id: str) -> str:
        with self._lock, self._db() as connection:
            annotation = connection.execute(
                "SELECT * FROM kb_annotations WHERE id = ?", (annotation_id,)
            ).fetchone()
            if annotation is None:
                self._delete_document(f"note:{annotation_id}")
                return "deleted"
            run = connection.execute(
                "SELECT * FROM test_runs WHERE id = ?", (annotation["run_id"],)
            ).fetchone()
            if run is None:
                self._delete_document(f"note:{annotation_id}")
                return "deleted"
            case = connection.execute(
                "SELECT name FROM test_cases WHERE id = ?", (run["case_id"],)
            ).fetchone()

        project_id = str(annotation["project_id"])
        run_id = str(annotation["run_id"])
        case_name = case["name"] if case else str(run["case_id"])
        label = ANNOTATION_LABELS.get(annotation["kind"], annotation["kind"])
        document_content = "\n".join(
            [
                f"# {label}：{case_name}",
                f"- 执行：{run_id}",
                f"- 项目：{project_id}",
                f"- 状态：{STATUS_LABELS.get(str(run['status']), run['status'])}",
                f"- 页面：{run['page_url'] or '（未记录）'}",
                f"- 作者：{annotation['author']}",
                "",
                "## 内容",
                annotation["content"],
            ]
        )
        collection_id = self.ensure_collection(project_id)
        return self._upsert_document(
            doc_id=f"note:{annotation_id}",
            collection_id=collection_id,
            project_id=project_id,
            source_type="annotation",
            source_ref=run_id,
            title=f"{label}：{case_name}",
            content=document_content,
            status=str(run["status"] or ""),
            page_url=str(run["page_url"] or ""),
            metadata={
                "runId": run_id,
                "kind": annotation["kind"],
                "author": annotation["author"],
            },
            run_id=run_id,
        )

    def similar_failures(self, run_id: str, limit: int = 5) -> list[dict[str, Any]]:
        normalized = run_id
        if not normalized.startswith("run:") and normalized.startswith("run-"):
            normalized = f"run:{normalized}"
        if normalized.startswith("run:"):
            normalized = normalized[4:]
        with self._lock, self._db() as connection:
            signatures = [
                row["signature_hash"]
                for row in connection.execute(
                    "SELECT signature_hash FROM kb_run_signatures WHERE run_id = ?",
                    (normalized,),
                ).fetchall()
            ]
            if not signatures:
                return []
            placeholders = ", ".join("?" for _ in signatures)
            rows = connection.execute(
                f"""
                SELECT rs.run_id,
                    COUNT(*) AS shared,
                    MAX(s.normalized_text) AS sample,
                    MAX(s.kind) AS kind
                FROM kb_run_signatures rs
                JOIN kb_error_signatures s
                  ON s.signature_hash = rs.signature_hash
                 AND s.project_id = rs.project_id
                WHERE rs.signature_hash IN ({placeholders})
                  AND rs.run_id != ?
                GROUP BY rs.run_id
                ORDER BY shared DESC
                LIMIT ?
                """,
                [*signatures, normalized, max(1, min(int(limit), 20))],
            ).fetchall()
            result: list[dict[str, Any]] = []
            for row in rows:
                doc = connection.execute(
                    "SELECT title, status FROM kb_documents WHERE id = ?",
                    (f"run:{row['run_id']}",),
                ).fetchone()
                result.append(
                    {
                        "runId": row["run_id"],
                        "title": doc["title"] if doc else row["run_id"],
                        "status": doc["status"] if doc else "",
                        "sharedSignatures": row["shared"],
                        "sample": row["sample"],
                        "kind": row["kind"],
                        "citation": f"run:{row['run_id']}",
                    }
                )
        return result

    def list_annotations(self, run_id: str) -> list[dict[str, Any]]:
        with self._lock, self._db() as connection:
            rows = connection.execute(
                "SELECT * FROM kb_annotations WHERE run_id = ? ORDER BY created_at",
                (run_id,),
            ).fetchall()
        return [self._annotation_row(row) for row in rows]

    def recent_annotations(
        self,
        project_id: str | None = None,
        limit: int = 20,
    ) -> list[dict[str, Any]]:
        query = "SELECT * FROM kb_annotations"
        params: list[Any] = []
        if project_id:
            query += " WHERE project_id = ?"
            params.append(project_id)
        query += " ORDER BY created_at DESC LIMIT ?"
        params.append(max(1, min(int(limit or 20), 100)))
        with self._lock, self._db() as connection:
            rows = connection.execute(query, params).fetchall()
        return [self._annotation_row(row) for row in rows]

    def add_ocr_note(
        self,
        project_id: str,
        content: str,
        *,
        title: str = "截图排查",
        run_id: str | None = None,
        author: str = "ocr",
    ) -> dict[str, Any]:
        """Persist an OCR diagnosis as a run note or a standalone KB document."""

        content = (content or "").strip()
        if not content:
            raise ValueError("排查报告不能为空")
        if run_id:
            annotation = self.add_annotation(run_id, "note", content, author=author)
            return {
                **annotation,
                "documentId": f"note:{annotation['id']}",
                "standalone": False,
            }

        collection_id = self.ensure_collection(project_id)
        note_id = f"note-{uuid.uuid4().hex[:12]}"
        now = _now()
        document_content = "\n".join(
            [
                f"# {title}",
                f"- 项目：{project_id}",
                f"- 作者：{author}",
                "",
                content,
            ]
        )
        self._upsert_document(
            doc_id=f"note:{note_id}",
            collection_id=collection_id,
            project_id=project_id,
            source_type="annotation",
            source_ref=f"ocr:{note_id}",
            title=title,
            content=document_content,
            status="",
            page_url="",
            metadata={"source": "ocr", "author": author},
        )
        return {
            "id": note_id,
            "runId": "",
            "projectId": project_id,
            "kind": "note",
            "author": author,
            "content": content,
            "createdAt": now,
            "documentId": f"note:{note_id}",
            "standalone": True,
        }

    @staticmethod
    def _annotation_row(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"],
            "runId": row["run_id"],
            "projectId": row["project_id"],
            "kind": row["kind"],
            "author": row["author"],
            "content": row["content"],
            "createdAt": row["created_at"],
        }

    # ---------------------------------------------------------------- helpers
    @staticmethod
    def _json(value: Any) -> dict[str, Any]:
        try:
            data = json.loads(value or "{}")
            return data if isinstance(data, dict) else {}
        except (TypeError, json.JSONDecodeError):
            return {}

    @staticmethod
    def _first_step(text: str) -> tuple[int | None, str]:
        for line in text.splitlines():
            match = re.match(r"^(\d+)\. \[[^\]]+\] (\S+) ", line)
            if match:
                return int(match.group(1)), match.group(2)
        return None, ""

    @staticmethod
    def _chunk_sections(content: str, max_chars: int = 1600) -> list[dict[str, Any]]:
        lines = content.splitlines()
        sections: list[tuple[str, int, str]] = []
        heading = "概述"
        start = 0
        buffer: list[str] = []
        for index, line in enumerate(lines):
            if line.startswith("## ") and buffer:
                sections.append((heading, start, "\n".join(buffer)))
                heading = line[3:].strip() or heading
                start = index
                buffer = [line]
            elif line.startswith("## "):
                heading = line[3:].strip() or heading
                start = index
                buffer = [line]
            else:
                buffer.append(line)
        if buffer:
            sections.append((heading, start, "\n".join(buffer)))

        chunks: list[dict[str, Any]] = []
        for section_heading, section_start, text in sections:
            section_lines = text.splitlines()
            step_positions = [
                index
                for index, line in enumerate(section_lines)
                if _STEP_LINE_RE.match(line)
            ]
            if step_positions:
                # Keep one step per chunk so citations point at the exact
                # failed step instead of the first step in a long run card.
                if step_positions[0] > 1:
                    preamble = "\n".join(section_lines[: step_positions[0]]).strip()
                    if preamble:
                        chunks.append(
                            {
                                "heading": section_heading,
                                "line_start": section_start + 1,
                                "line_end": section_start + step_positions[0],
                                "text": preamble,
                            }
                        )
                for order, position in enumerate(step_positions):
                    end = (
                        step_positions[order + 1]
                        if order + 1 < len(step_positions)
                        else len(section_lines)
                    )
                    chunk_text = "\n".join(section_lines[position:end]).strip()
                    if chunk_text:
                        chunks.append(
                            {
                                "heading": section_heading,
                                "line_start": section_start + position + 1,
                                "line_end": section_start + end,
                                "text": chunk_text,
                            }
                        )
                continue

            position = 0
            while position < len(section_lines):
                end = position
                size = 0
                while end < len(section_lines):
                    length = len(section_lines[end]) + 1
                    if end > position and size + length > max_chars:
                        break
                    size += length
                    end += 1
                chunk_text = "\n".join(section_lines[position:end]).strip()
                if chunk_text:
                    chunks.append(
                        {
                            "heading": section_heading,
                            "line_start": section_start + position + 1,
                            "line_end": section_start + end,
                            "text": chunk_text,
                        }
                    )
                position = end
        return chunks
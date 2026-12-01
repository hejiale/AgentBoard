"""Static API ↔ page index for a project.

The scanner works on ordinary source folders, not on a fixed framework:

* ``apiDirs``     — files that wrap service calls (e.g. ``apps/*/src/api``)
* ``serviceDirs`` — generated/typed service clients (fallback when no Swagger)
* ``swaggerDirs`` — OpenAPI / Swagger JSON (best source for method + path)
* ``pageDirs``    — pages / components that import API wrappers
* ``routerFiles`` — route definitions used to attach a URL path to a page

Results are stored in ``agentboard.db`` so the knowledge-base UI can answer
"this API belongs to which page?" for a selected project.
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
from typing import Any, Iterable, Iterator
from urllib.parse import urlsplit

from agentboard.config import Settings

DEFAULT_EXCLUDES = [
    "node_modules",
    "dist",
    "build",
    "out",
    "coverage",
    ".turbo",
    ".git",
    ".next",
    ".cache",
]

DEFAULT_CONFIG: dict[str, Any] = {
    "enabled": True,
    "autoScan": True,
    "apiDirs": ["apps/*/src/api", "src/api"],
    "pageDirs": [
        "apps/*/src/pages",
        "apps/*/src/components",
        "src/pages",
        "src/components",
    ],
    "storeDirs": ["apps/*/src/store", "src/store"],
    "serviceDirs": ["packages/network/src/services", "src/services", "src/api"],
    "swaggerDirs": ["packages/network/src/swagger", "swagger", "src/swagger"],
    "routerFiles": [
        "apps/*/src/router/*.tsx",
        "apps/*/src/router/*.ts",
        "src/router/*.tsx",
        "src/router/*.ts",
        "src/router.tsx",
        "src/routes.tsx",
    ],
    "exclude": DEFAULT_EXCLUDES,
}

LIST_KEYS = (
    "apiDirs",
    "pageDirs",
    "storeDirs",
    "serviceDirs",
    "swaggerDirs",
    "routerFiles",
    "exclude",
)
HTTP_METHODS = {"get", "post", "put", "delete", "patch", "head", "options"}

_REQUEST_RE = re.compile(r"@request\s+([A-Za-z]+)\s*:\s*(\S+)")
_NAME_RE = re.compile(r"@name\s+([A-Za-z0-9_]+)")
_SUMMARY_RE = re.compile(r"@summary\s+(.+)")
_METHOD_ASSIGN_RE = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*", re.MULTILINE)

_CLASS_RE = re.compile(r"export\s+class\s+([A-Za-z0-9_]+)")
_GETTER_RE = re.compile(
    r"get\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(\s*\)\s*\{\s*"
    r"return\s+this\.factory\.create\(\s*([A-Za-z0-9_]+)\s*\)",
    re.DOTALL,
)
_IMPORT_CLASS_RE = re.compile(
    r"import\s*\{([^}]*)\}\s*from\s*['\"]@bw-web/network/services/([^/'\"]+)(?:/index)?['\"]",
    re.DOTALL,
)
_INSTANCE_RE = re.compile(
    r"(?:export\s+)?const\s+([A-Za-z_][A-Za-z0-9_]*)\s*=\s*new\s+([A-Za-z0-9_]+)\s*\("
)
_SERVICE_VAR_RE = re.compile(
    r"(?:export\s+)?const\s+([A-Za-z_][A-Za-z0-9_]*)\s*=\s*"
    r"([A-Za-z_][A-Za-z0-9_]*)\.([A-Za-z_][A-Za-z0-9_]*)\s*;"
)
_EXPORT_FUNC_RE = re.compile(
    r"export\s+(?:const|let)\s+([A-Za-z_][A-Za-z0-9_]*)\s*="
    r"|export\s+(?:async\s+)?function\s+([A-Za-z_][A-Za-z0-9_]*)\s*\("
)
_CALL_RE = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)\.([A-Za-z_][A-Za-z0-9_]*)\s*\(")
_IMPORT_RE = re.compile(
    r"import\s+(?:type\s+)?(\{[^}]*\}|[A-Za-z_][A-Za-z0-9_]*)\s+from\s+['\"]([^'\"]+)['\"]",
    re.DOTALL,
)
_LOCAL_IMPORT_RE = re.compile(
    r"import\s+([A-Za-z_][A-Za-z0-9_]*)\s+from\s+['\"](@/pages/[^'\"]+)['\"]"
)
_LAZY_IMPORT_RE = re.compile(r"import\(\s*['\"](@/pages/[^'\"]+)['\"]\s*\)")
_PAGES_ENTRY_RE = re.compile(
    r"([A-Za-z_][A-Za-z0-9_]*)\s*:\s*(?:[A-Za-z_][A-Za-z0-9_]*\(\s*)*"
    r"(?:lazy\(\s*\(\)\s*=>\s*import\(\s*['\"]([^'\"]+)['\"]\s*\)\s*\)|"
    r"([A-Za-z_][A-Za-z0-9_]*))",
    re.DOTALL,
)
_ROUTE_PATH_RE = re.compile(
    r"path\s*:\s*['\"`]([^'\"`]+)['\"`]"
    r"|path\s*=\s*\{\s*([A-Za-z0-9_.]+)\s*\}"
)
_ROUTE_ELEMENT_RE = re.compile(r"element\s*[:=]\s*([^\n]+)")
_PAGES_PATHS_BLOCK_RE = re.compile(
    r"PAGE_PATHS\s*=\s*\{(.*?)\}\s*(?:as\s+const)?",
    re.DOTALL,
)
_PAGE_PATH_ENTRY_RE = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)\s*:\s*['\"]([^'\"]+)['\"]")
_PAGES_USAGE_RE = re.compile(r"Pages\.([A-Za-z0-9_.]+)")
_LITERAL_RE = re.compile(
    r"(?:(get|post|put|delete|patch)\s*(?:<[^>]*>)?\(\s*"
    r"|url\s*:\s*)['\"`](/[^'\"`\s]+)['\"`]",
    re.IGNORECASE,
)


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _sha1(value: str) -> str:
    return hashlib.sha1(value.encode("utf-8")).hexdigest()


def _lower_first(value: str) -> str:
    return value[:1].lower() + value[1:] if value else value


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def _safe_glob(pattern: str) -> str | None:
    value = str(pattern or "").replace("\\", "/").strip().strip("/")
    if not value or value.startswith("/") or re.match(r"^[A-Za-z]:", value):
        return None
    if any(part == ".." for part in value.split("/")):
        return None
    return value


def _excluded(path: Path, root: Path, excludes: set[str]) -> bool:
    try:
        relative = path.relative_to(root)
    except ValueError:
        return True
    return any(part in excludes for part in relative.parts)


def _iter_files(
    root: Path,
    patterns: Iterable[str],
    suffixes: tuple[str, ...],
    excludes: set[str],
) -> list[Path]:
    result: list[Path] = []
    seen: set[str] = set()
    for raw in patterns:
        pattern = _safe_glob(raw)
        if not pattern:
            continue
        try:
            matches = list(root.glob(pattern))
        except (OSError, ValueError):
            continue
        for match in matches:
            if not match.exists():
                continue
            candidates = [match] if match.is_file() else [
                item for item in match.rglob("*") if item.is_file()
            ]
            for candidate in candidates:
                if candidate.suffix.lower() not in suffixes:
                    continue
                if _excluded(candidate, root, excludes):
                    continue
                key = str(candidate.resolve()).lower()
                if key in seen:
                    continue
                seen.add(key)
                result.append(candidate)
    return result


def _app_name(path: Path, root: Path) -> str:
    try:
        parts = path.relative_to(root).parts
    except ValueError:
        return root.name
    if "apps" in parts:
        index = parts.index("apps")
        if index + 1 < len(parts):
            return parts[index + 1]
    if "src" in parts:
        index = parts.index("src")
        if index > 0:
            return parts[index - 1]
    return root.name


def _app_root(path: Path, root: Path) -> Path:
    try:
        parts = path.relative_to(root).parts
    except ValueError:
        return root
    if "apps" in parts:
        index = parts.index("apps")
        if index + 1 < len(parts):
            return root.joinpath(*parts[: index + 2])
    if "src" in parts:
        index = parts.index("src")
        return root.joinpath(*parts[:index]) if index else root
    return root


def _workspace_root(root: Path) -> Path:
    """Find the monorepo root when the selected project is a single app."""

    current = root
    for _ in range(5):
        if (current / "pnpm-workspace.yaml").is_file():
            return current
        if (current / "packages" / "network").is_dir():
            return current
        if (current / ".git").exists() and current != root:
            return current
        if current.parent == current:
            break
        current = current.parent
    return root


class ApiIndexStore:
    """SQLite-backed API ↔ page index."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.path = settings.db_path
        self._lock = threading.RLock()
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
                CREATE TABLE IF NOT EXISTS kb_api_configs (
                    project_id TEXT PRIMARY KEY,
                    config_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS kb_api_endpoints (
                    id           TEXT PRIMARY KEY,
                    project_id   TEXT NOT NULL,
                    domain       TEXT NOT NULL DEFAULT '',
                    method       TEXT NOT NULL,
                    path         TEXT NOT NULL,
                    operation_id TEXT NOT NULL DEFAULT '',
                    summary      TEXT NOT NULL DEFAULT '',
                    tags         TEXT NOT NULL DEFAULT '',
                    service_file TEXT NOT NULL DEFAULT '',
                    service_name TEXT NOT NULL DEFAULT '',
                    updated_at   TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_kb_api_endpoints_project
                    ON kb_api_endpoints(project_id, path);
                CREATE TABLE IF NOT EXISTS kb_api_pages (
                    id          INTEGER PRIMARY KEY AUTOINCREMENT,
                    project_id  TEXT NOT NULL,
                    endpoint_id TEXT NOT NULL,
                    app         TEXT NOT NULL DEFAULT '',
                    page_file   TEXT NOT NULL,
                    route_path  TEXT NOT NULL DEFAULT '',
                    confidence  TEXT NOT NULL DEFAULT 'medium',
                    evidence    TEXT NOT NULL DEFAULT '',
                    updated_at  TEXT NOT NULL,
                    UNIQUE(project_id, endpoint_id, page_file, route_path)
                );
                CREATE INDEX IF NOT EXISTS idx_kb_api_pages_endpoint
                    ON kb_api_pages(endpoint_id, page_file);
                CREATE TABLE IF NOT EXISTS kb_api_scan_runs (
                    id         TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL,
                    status     TEXT NOT NULL,
                    stats_json TEXT NOT NULL DEFAULT '{}',
                    error      TEXT NOT NULL DEFAULT '',
                    started_at TEXT NOT NULL,
                    finished_at TEXT
                );
                """
            )

    # ---------------------------------------------------------------- config
    def get_config(self, project_id: str) -> dict[str, Any]:
        with self._lock, self._db() as connection:
            row = connection.execute(
                "SELECT config_json FROM kb_api_configs WHERE project_id = ?",
                (project_id,),
            ).fetchone()
        if row is None:
            return self.default_config()
        try:
            raw = json.loads(row["config_json"])
        except json.JSONDecodeError:
            raw = {}
        return self.normalize_config(raw)

    def default_config(self) -> dict[str, Any]:
        return json.loads(json.dumps(DEFAULT_CONFIG))

    def normalize_config(self, raw: dict[str, Any] | None) -> dict[str, Any]:
        config = self.default_config()
        if not isinstance(raw, dict):
            return config
        config["enabled"] = bool(raw.get("enabled", config["enabled"]))
        config["autoScan"] = bool(raw.get("autoScan", config["autoScan"]))
        for key in LIST_KEYS:
            value = raw.get(key)
            if isinstance(value, list):
                items = []
                for item in value:
                    text = str(item or "").replace("\\", "/").strip()
                    if text and text not in items:
                        items.append(text)
                config[key] = items
        return config

    def save_config(self, project_id: str, config: dict[str, Any]) -> dict[str, Any]:
        normalized = self.normalize_config(config)
        with self._lock, self._db() as connection:
            connection.execute(
                """
                INSERT INTO kb_api_configs (project_id, config_json, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(project_id) DO UPDATE SET
                    config_json = excluded.config_json,
                    updated_at = excluded.updated_at
                """,
                (
                    project_id,
                    json.dumps(normalized, ensure_ascii=False),
                    _now(),
                ),
            )
        return normalized

    # ---------------------------------------------------------------- scanning
    def scan(
        self,
        project_id: str,
        config: dict[str, Any] | None = None,
        force: bool = True,
    ) -> dict[str, Any]:
        project = self.settings.project_by_id(project_id)
        if project is None:
            raise ValueError("项目不存在")
        root = Path(project["path"])
        if not root.is_dir():
            raise ValueError(f"项目目录不存在：{root}")
        if config is not None:
            active = self.save_config(project_id, config)
        else:
            active = self.get_config(project_id)
        if not active.get("enabled", True):
            return {
                "ok": True,
                "skipped": True,
                "reason": "接口索引未启用",
                "stats": self.stats(project_id),
            }

        started = time.perf_counter()
        run_id = f"api-scan-{uuid.uuid4().hex[:10]}"
        started_at = _now()
        with self._lock, self._db() as connection:
            connection.execute(
                """
                INSERT INTO kb_api_scan_runs
                    (id, project_id, status, started_at)
                VALUES (?, ?, 'running', ?)
                """,
                (run_id, project_id, started_at),
            )

        try:
            result = self._scan_project(project_id, root, active)
        except Exception as exc:  # noqa: BLE001 - expose the failure to the UI
            with self._lock, self._db() as connection:
                connection.execute(
                    """
                    UPDATE kb_api_scan_runs SET status = 'error', error = ?,
                        finished_at = ?
                    WHERE id = ?
                    """,
                    (str(exc)[:1000], _now(), run_id),
                )
            raise

        with self._lock, self._db() as connection:
            existing_edges = connection.execute(
                "SELECT COUNT(*) FROM kb_api_pages WHERE project_id = ?",
                (project_id,),
            ).fetchone()[0]
        if (
            existing_edges > 0
            and not result["edges"]
            and result["stats"].get("pageFiles", 0) > 0
        ):
            message = (
                "接口索引没有解析到任何页面关联，但已有旧索引；已保留旧索引。"
                "源码可能被安全软件加密 / 拦截，请把客户端加入白名单，"
                "或使用 backend venv 的 python 运行 api-index-scan。"
            )
            with self._lock, self._db() as connection:
                connection.execute(
                    """
                    UPDATE kb_api_scan_runs SET status = 'error', error = ?,
                        finished_at = ?
                    WHERE id = ?
                    """,
                    (message, _now(), run_id),
                )
            raise ValueError(message)

        duration_ms = int((time.perf_counter() - started) * 1000)
        with self._lock, self._db() as connection:
            connection.execute(
                "DELETE FROM kb_api_pages WHERE project_id = ?", (project_id,)
            )
            connection.execute(
                "DELETE FROM kb_api_endpoints WHERE project_id = ?", (project_id,)
            )
            connection.executemany(
                """
                INSERT INTO kb_api_endpoints (
                    id, project_id, domain, method, path, operation_id, summary,
                    tags, service_file, service_name, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        item["id"],
                        project_id,
                        item["domain"],
                        item["method"],
                        item["path"],
                        item["operationId"],
                        item["summary"],
                        item["tags"],
                        item["serviceFile"],
                        item["serviceName"],
                        _now(),
                    )
                    for item in result["endpoints"]
                ],
            )
            connection.executemany(
                """
                INSERT OR IGNORE INTO kb_api_pages (
                    project_id, endpoint_id, app, page_file, route_path,
                    confidence, evidence, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        project_id,
                        edge["endpointId"],
                        edge["app"],
                        edge["pageFile"],
                        edge["routePath"],
                        edge["confidence"],
                        edge["evidence"],
                        _now(),
                    )
                    for edge in result["edges"]
                ],
            )
            stats = {
                **result["stats"],
                "durationMs": duration_ms,
                "endpoints": len(result["endpoints"]),
                "mappedEndpoints": len(
                    {edge["endpointId"] for edge in result["edges"]}
                ),
                "edges": len(result["edges"]),
                "pages": len({edge["pageFile"] for edge in result["edges"]}),
            }
            connection.execute(
                """
                UPDATE kb_api_scan_runs SET status = 'done', stats_json = ?,
                    finished_at = ?
                WHERE id = ?
                """,
                (json.dumps(stats, ensure_ascii=False), _now(), run_id),
            )
        return {
            "ok": True,
            "runId": run_id,
            "config": active,
            "stats": stats,
        }

    def _scan_project(
        self, project_id: str, root: Path, config: dict[str, Any]
    ) -> dict[str, Any]:
        excludes = {str(item).lower() for item in config.get("exclude", [])}
        workspace_root = _workspace_root(root)
        api_files = _iter_files(
            root, config.get("apiDirs", []), (".ts", ".tsx", ".js", ".jsx"), excludes
        )
        page_files = _iter_files(
            root, config.get("pageDirs", []), (".ts", ".tsx", ".js", ".jsx"), excludes
        )
        store_files = _iter_files(
            root, config.get("storeDirs", []), (".ts", ".tsx"), excludes
        )
        service_files = _iter_files(
            root, config.get("serviceDirs", []), (".ts", ".tsx"), excludes
        )
        swagger_files = _iter_files(
            root, config.get("swaggerDirs", []), (".json",), excludes
        )
        if workspace_root != root:
            service_files = self._merge_files(
                service_files,
                _iter_files(
                    workspace_root,
                    config.get("serviceDirs", []),
                    (".ts", ".tsx"),
                    excludes,
                ),
            )
            swagger_files = self._merge_files(
                swagger_files,
                _iter_files(
                    workspace_root,
                    config.get("swaggerDirs", []),
                    (".json",),
                    excludes,
                ),
            )
        router_files = _iter_files(
            root, config.get("routerFiles", []), (".ts", ".tsx"), excludes
        )

        endpoints = self._endpoints(
            project_id, root, workspace_root, service_files, swagger_files
        )
        wrappers = self._wrappers(root, api_files, service_files)
        routes = self._routes(root, router_files)
        lookup = self._build_endpoint_lookup(endpoints)
        store_actions = self._store_actions(root, store_files, wrappers, lookup)
        known_files = {
            str(file.relative_to(root)).replace("\\", "/")
            for file in (*page_files, *api_files, *router_files)
        }
        edges = self._page_edges(
            root, page_files, wrappers, routes, lookup, known_files, store_actions
        )
        return {
            "endpoints": list(endpoints.values()),
            "edges": edges,
            "stats": {
                "apiFiles": len(api_files),
                "pageFiles": len(page_files),
                "storeFiles": len(store_files),
                "serviceFiles": len(service_files),
                "swaggerFiles": len(swagger_files),
                "routerFiles": len(router_files),
                "workspaceRoot": str(workspace_root),
            },
        }

    # --------------------------------------------------------------- endpoints
    def _endpoints(
        self,
        project_id: str,
        root: Path,
        workspace_root: Path,
        service_files: list[Path],
        swagger_files: list[Path],
    ) -> dict[str, dict[str, Any]]:
        endpoints: dict[str, dict[str, Any]] = {}

        def add(
            domain: str,
            method: str,
            path: str,
            *,
            operation_id: str = "",
            summary: str = "",
            tags: str = "",
            service_file: str = "",
            service_name: str = "",
            source_file: Path | None = None,
        ) -> None:
            method = method.upper()
            path = path.strip()
            if not path.startswith("/"):
                return
            key = _sha1(f"{project_id}|{domain}|{method}|{path}|{operation_id}")[:14]
            existing = endpoints.get(key)
            if existing is None:
                endpoints[key] = {
                    "id": f"api-{key}",
                    "domain": domain,
                    "method": method,
                    "path": path,
                    "operationId": operation_id,
                    "summary": summary,
                    "tags": tags,
                    "serviceFile": service_file,
                    "serviceName": service_name,
                }
            else:
                if not existing["summary"] and summary:
                    existing["summary"] = summary
                if not existing["tags"] and tags:
                    existing["tags"] = tags
                if not existing["serviceFile"] and service_file:
                    existing["serviceFile"] = service_file
                if not existing["serviceName"] and service_name:
                    existing["serviceName"] = service_name

        for file in swagger_files:
            try:
                data = json.loads(_read(file))
            except json.JSONDecodeError:
                continue
            if not isinstance(data, dict):
                continue
            domain = file.parent.name
            paths = data.get("paths")
            if not isinstance(paths, dict):
                continue
            for path, operations in paths.items():
                if not isinstance(operations, dict):
                    continue
                for method, operation in operations.items():
                    if method.lower() not in HTTP_METHODS:
                        continue
                    if not isinstance(operation, dict):
                        operation = {}
                    tags = operation.get("tags") or []
                    add(
                        domain,
                        method,
                        str(path),
                        operation_id=str(operation.get("operationId") or ""),
                        summary=str(operation.get("summary") or ""),
                        tags=", ".join(str(item) for item in tags),
                        source_file=file,
                    )

        for file in service_files:
            if file.name in {
                "api-schemas.ts",
                "data-contracts.ts",
                "http-client.ts",
                "index.ts",
            }:
                continue
            text = _read(file)
            if "@request" not in text:
                continue
            domain = file.parent.name
            class_match = _CLASS_RE.search(text)
            service_name = class_match.group(1) if class_match else file.stem
            blocks = re.split(r"(?=/\*\*)", text)
            for block in blocks:
                request_match = _REQUEST_RE.search(block)
                if not request_match:
                    continue
                method = request_match.group(1).upper()
                path = request_match.group(2).strip()
                name_match = _NAME_RE.search(block)
                operation_id = (
                    _lower_first(name_match.group(1)) if name_match else ""
                )
                summary_match = _SUMMARY_RE.search(block)
                summary = summary_match.group(1).strip() if summary_match else ""
                # The method assignment usually follows the JSDoc block.
                body = block[block.find("*/") + 2 :] if "*/" in block else block
                assign_match = _METHOD_ASSIGN_RE.search(body)
                if not operation_id and assign_match:
                    operation_id = assign_match.group(1)
                add(
                    domain,
                    method,
                    path,
                    operation_id=operation_id,
                    summary=summary,
                    service_file=str(self._relative(file, root, workspace_root)).replace("\\", "/"),
                    service_name=service_name,
                    source_file=file,
                )
        return endpoints

    @staticmethod
    def _merge_files(first: list[Path], second: list[Path]) -> list[Path]:
        result: list[Path] = []
        seen: set[str] = set()
        for path in [*first, *second]:
            key = str(path.resolve()).lower()
            if key in seen:
                continue
            seen.add(key)
            result.append(path)
        return result

    @staticmethod
    def _relative(path: Path, root: Path, workspace_root: Path) -> str:
        for base in (root, workspace_root):
            try:
                return str(path.relative_to(base)).replace("\\", "/")
            except ValueError:
                continue
        return str(path).replace("\\", "/")

    # ---------------------------------------------------------------- wrappers
    def _wrappers(
        self,
        root: Path,
        api_files: list[Path],
        service_files: list[Path],
    ) -> dict[tuple[str, str], list[dict[str, Any]]]:
        getters: dict[tuple[str, str], str] = {}
        for file in service_files:
            domain = file.parent.name
            text = _read(file)
            if file.name == "index.ts":
                for getter, cls in _GETTER_RE.findall(text):
                    getters[(domain, getter)] = cls

        # Class name -> domain (from service imports in each app config).
        class_domains: dict[str, str] = {}
        config_texts: dict[Path, str] = {}
        for file in api_files:
            app_root = _app_root(file, root)
            if app_root in config_texts:
                continue
            text = ""
            config_dir = app_root / "src" / "config"
            if config_dir.is_dir():
                for config_file in config_dir.rglob("*.ts"):
                    text += "\n" + _read(config_file)
            config_file = app_root / "src" / "config.ts"
            if config_file.is_file():
                text += "\n" + _read(config_file)
            config_texts[app_root] = text
            for names, domain in _IMPORT_CLASS_RE.findall(text):
                for name in re.findall(r"[A-Za-z0-9_]+", names):
                    class_domains.setdefault(name, domain)

        domain_instances: dict[tuple[str, str], str] = {}
        for file in api_files:
            app_root = _app_root(file, root)
            app = _app_name(file, root)
            text = config_texts.get(app_root, "")
            for names, domain in _IMPORT_CLASS_RE.findall(text):
                for name in re.findall(r"[A-Za-z0-9_]+", names):
                    class_domains.setdefault(name, domain)
            for var, cls in _INSTANCE_RE.findall(text):
                domain = class_domains.get(cls)
                if domain:
                    domain_instances[(app, var)] = domain

        wrappers: dict[tuple[str, str], list[dict[str, Any]]] = {}
        for file in api_files:
            app = _app_name(file, root)
            text = _read(file)
            service_vars: dict[str, tuple[str, str]] = {}
            for var, owner, getter in _SERVICE_VAR_RE.findall(text):
                domain = domain_instances.get((app, owner))
                if domain and (domain, getter) in getters:
                    service_vars[var] = (domain, getters[(domain, getter)])
                else:
                    for (candidate_domain, candidate_getter), cls in getters.items():
                        if candidate_getter == getter:
                            service_vars[var] = (candidate_domain, cls)
                            break

            if not service_vars:
                continue

            blocks = list(_EXPORT_FUNC_RE.finditer(text))
            for index, match in enumerate(blocks):
                name = match.group(1) or match.group(2)
                end = blocks[index + 1].start() if index + 1 < len(blocks) else len(text)
                body = text[match.start() : end]
                seen: set[tuple[str, str]] = set()
                for owner, method in _CALL_RE.findall(body):
                    if owner not in service_vars:
                        continue
                    domain, cls = service_vars[owner]
                    key = (domain, method)
                    if key in seen:
                        continue
                    seen.add(key)
                    wrappers.setdefault((app, name), []).append(
                        {
                            "domain": domain,
                            "class": cls,
                            "method": method,
                            "file": str(file.relative_to(root)).replace("\\", "/"),
                        }
                    )
        return wrappers

    # ------------------------------------------------------------------ routes
    def _routes(
        self,
        root: Path,
        router_files: list[Path],
    ) -> dict[str, list[str]]:
        routes: dict[str, list[str]] = {}
        for file in router_files:
            app = _app_name(file, root)
            text = _read(file)
            constants = self._page_path_constants(root, app)
            local_imports: dict[str, str] = {}
            for local, path in _LOCAL_IMPORT_RE.findall(text):
                local_imports[local] = path
            page_aliases: dict[str, str] = {}
            for key, lazy_path, local in _PAGES_ENTRY_RE.findall(text):
                target = lazy_path or local_imports.get(local, "")
                if target:
                    page_aliases[key] = target
            for key, path in local_imports.items():
                page_aliases.setdefault(key, path)

            entries = list(_ROUTE_PATH_RE.finditer(text))
            for index, match in enumerate(entries):
                route_path = (match.group(1) or constants.get(match.group(2), "")).strip()
                route_path = re.sub(
                    r"\$\{PAGE_PATHS\.([A-Za-z0-9_]+)\}",
                    lambda item: constants.get(
                        f"PAGE_PATHS.{item.group(1)}", item.group(0)
                    ),
                    route_path,
                )
                if not route_path or route_path.startswith("*"):
                    continue
                end = entries[index + 1].start() if index + 1 < len(entries) else len(text)
                chunk = text[match.start() : end]
                element_match = _ROUTE_ELEMENT_RE.search(chunk)
                if not element_match:
                    continue
                element = element_match.group(1)
                usage = _PAGES_USAGE_RE.search(element)
                if usage:
                    key = usage.group(1).split(".")[-1]
                    target = page_aliases.get(key)
                else:
                    local = re.search(r"<([A-Za-z_][A-Za-z0-9_]*)", element)
                    target = local_imports.get(local.group(1)) if local else None
                if not target:
                    continue
                page_file = self._resolve_page_file(root, app, target)
                if not page_file:
                    continue
                normalized = route_path if route_path.startswith("/") else f"/{route_path}"
                routes.setdefault(page_file, [])
                if normalized not in routes[page_file]:
                    routes[page_file].append(normalized)
        return routes

    def _page_path_constants(self, root: Path, app: str) -> dict[str, str]:
        app_root = root / "apps" / app if (root / "apps" / app).is_dir() else root
        result: dict[str, str] = {}
        candidates = [
            app_root / "src" / "constants.ts",
            app_root / "src" / "constants.tsx",
            app_root / "src" / "constants" / "index.ts",
        ]
        for file in candidates:
            if not file.is_file():
                continue
            text = _read(file)
            block = _PAGES_PATHS_BLOCK_RE.search(text)
            if not block:
                continue
            for key, value in _PAGE_PATH_ENTRY_RE.findall(block.group(1)):
                result[f"PAGE_PATHS.{key}"] = value
        return result

    def _resolve_page_file(self, root: Path, app: str, target: str) -> str:
        if target.startswith("@/pages/"):
            app_root = (
                root / "apps" / app
                if (root / "apps" / app).is_dir()
                else root
            )
            base = app_root / "src" / target[2:]
        else:
            base = root / target
        candidates = [
            base,
            base.with_suffix(".tsx"),
            base.with_suffix(".ts"),
            base / "index.tsx",
            base / "index.ts",
        ]
        for candidate in candidates:
            if candidate.is_file():
                try:
                    return str(candidate.relative_to(root)).replace("\\", "/")
                except ValueError:
                    return str(candidate).replace("\\", "/")
        return ""

    def _store_actions(
        self,
        root: Path,
        store_files: list[Path],
        wrappers: dict[tuple[str, str], list[dict[str, Any]]],
        lookup: dict[tuple[str, ...], str],
    ) -> dict[tuple[str, str], list[str]]:
        """Map zustand/object store actions to API endpoints.

        ``login: async () => { await baseLogin(...) }`` becomes
        ``(app, "login") -> [endpoint id]`` so a page using
        ``useStore((state) => state.login)`` can be linked precisely.
        """

        result: dict[tuple[str, str], set[str]] = {}
        for file in store_files:
            app = _app_name(file, root)
            text = _read(file)
            imported: set[str] = set()
            for match in _IMPORT_RE.finditer(text):
                if not match.group(2).startswith("@/api"):
                    continue
                imported.update(re.findall(r"[A-Za-z_][A-Za-z0-9_]*", match.group(1)))
            if not imported:
                continue
            actions = list(
                re.finditer(
                    r"^\s{2}([A-Za-z_][A-Za-z0-9_]*)\s*:\s*(?:async\s*)?\(",
                    text,
                    re.MULTILINE,
                )
            )
            for index, match in enumerate(actions):
                name = match.group(1)
                end = actions[index + 1].start() if index + 1 < len(actions) else len(text)
                body = text[match.start() : end]
                for wrapper in imported:
                    if not re.search(rf"\b{re.escape(wrapper)}\s*\(", body):
                        continue
                    entries = wrappers.get((app, wrapper)) or wrappers.get(("", wrapper))
                    for entry in entries or []:
                        endpoint_id = self._endpoint_id_for(entry, lookup)
                        if endpoint_id:
                            result.setdefault((app, name), set()).add(endpoint_id)
        return {key: sorted(value) for key, value in result.items()}

    # ------------------------------------------------------------- page edges
    def _page_edges(
        self,
        root: Path,
        page_files: list[Path],
        wrappers: dict[tuple[str, str], list[dict[str, Any]]],
        routes: dict[str, list[str]],
        lookup: dict[tuple[str, ...], str],
        known_files: set[str],
        store_actions: dict[tuple[str, str], list[str]],
    ) -> list[dict[str, Any]]:
        edges: list[dict[str, Any]] = []
        seen: set[tuple[str, str, str]] = set()
        file_endpoints: dict[str, set[str]] = {}
        texts: dict[Path, str] = {}
        local_imports: dict[str, list[str]] = {}
        app_roots: dict[str, str] = {}
        for file in page_files:
            texts[file] = _read(file)
            relative = str(file.relative_to(root)).replace("\\", "/")
            app_roots[relative] = _app_root(file, root).relative_to(root).as_posix()
        for file in page_files:
            app = _app_name(file, root)
            text = texts[file]
            relative = str(file.relative_to(root)).replace("\\", "/")
            local_imports[relative] = self._local_import_sources(text)
            route_paths = self._route_paths_for(relative, routes)
            for match in _IMPORT_RE.finditer(text):
                source = match.group(2)
                if not source.startswith("@/api"):
                    continue
                names = re.findall(r"[A-Za-z_][A-Za-z0-9_]*", match.group(1))
                for name in names:
                    if name in {"type", "as"}:
                        continue
                    entries = wrappers.get((app, name)) or wrappers.get(("", name))
                    if not entries:
                        continue
                    usage_count = len(re.findall(rf"\b{re.escape(name)}\b", text))
                    for entry in entries:
                        endpoint_id = self._endpoint_id_for(entry, lookup)
                        if not endpoint_id:
                            continue
                        route = route_paths[0] if route_paths else ""
                        key = (endpoint_id, relative, route)
                        if key in seen:
                            continue
                        seen.add(key)
                        file_endpoints.setdefault(relative, set()).add(endpoint_id)
                        edges.append(
                            {
                                "endpointId": endpoint_id,
                                "app": app,
                                "pageFile": relative,
                                "routePath": route,
                                "confidence": "high" if usage_count > 1 else "medium",
                                "evidence": f"import {name} from {source}",
                            }
                        )

            action_names = set(
                re.findall(r"\bstate\.([A-Za-z_][A-Za-z0-9_]*)", text)
            )
            action_names.update(
                re.findall(r"\bgetState\(\)\.([A-Za-z_][A-Za-z0-9_]*)", text)
            )
            for block in re.findall(
                r"const\s*\{([^}]*)\}\s*=\s*use[A-Za-z0-9_]*Store", text
            ):
                action_names.update(
                    re.findall(r"[A-Za-z_][A-Za-z0-9_]*", block)
                )
            for action in action_names:
                for endpoint_id in store_actions.get((app, action), []):
                    route = route_paths[0] if route_paths else ""
                    key = (endpoint_id, relative, route)
                    if key in seen:
                        continue
                    seen.add(key)
                    file_endpoints.setdefault(relative, set()).add(endpoint_id)
                    edges.append(
                        {
                            "endpointId": endpoint_id,
                            "app": app,
                            "pageFile": relative,
                            "routePath": route,
                            "confidence": "high",
                            "evidence": f"store action {action}",
                        }
                    )

        # A page often calls an API through a local component (modal, tab,
        # table widget).  Propagate component edges up to the importing page so
        # the result answers "which page should I open?" rather than only
        # naming the component file.
        for _ in range(5):
            changed = False
            for file in page_files:
                relative = str(file.relative_to(root)).replace("\\", "/")
                visible = "/src/pages/" in f"/{relative}"
                route_paths = self._route_paths_for(relative, routes)
                route = route_paths[0] if route_paths else ""
                app = _app_name(file, root)
                for source in local_imports.get(relative, []):
                    dependency = self._resolve_import_file(
                        relative,
                        app_roots.get(relative, "."),
                        source,
                        known_files,
                    )
                    if not dependency:
                        continue
                    for endpoint_id in file_endpoints.get(dependency, set()):
                        if endpoint_id in file_endpoints.get(relative, set()):
                            continue
                        file_endpoints.setdefault(relative, set()).add(endpoint_id)
                        changed = True
                        if not visible:
                            continue
                        key = (endpoint_id, relative, route)
                        if key in seen:
                            continue
                        seen.add(key)
                        edges.append(
                            {
                                "endpointId": endpoint_id,
                                "app": app,
                                "pageFile": relative,
                                "routePath": route,
                                "confidence": "medium",
                                "evidence": f"via {dependency}",
                            }
                        )
            if not changed:
                break
        return edges

    @staticmethod
    def _local_import_sources(text: str) -> list[str]:
        sources: list[str] = []
        for match in re.finditer(
            r"(?:import|export)\s+(?:[^'\"]*?\s+from\s+)?['\"]([^'\"]+)['\"]", text
        ):
            source = match.group(1)
            if source.startswith("./") or source.startswith("../") or source.startswith("@/"):
                sources.append(source)
        return sources

    def _resolve_import_file(
        self,
        current_relative: str,
        app_root_relative: str,
        source: str,
        known_files: set[str],
    ) -> str:
        if source.startswith("@/"):
            base = f"{app_root_relative}/src/{source[2:]}"
        else:
            parent = str(Path(current_relative).parent).replace("\\", "/")
            base = f"{parent}/{source}"
        base = re.sub(r"/+", "/", base)
        while "/./" in base:
            base = base.replace("/./", "/")
        # Normalise a small, controlled amount of ../ without touching disk.
        parts: list[str] = []
        for part in base.split("/"):
            if part in ("", "."):
                continue
            if part == "..":
                if parts:
                    parts.pop()
                continue
            parts.append(part)
        base = "/".join(parts)
        candidates = [
            base,
            f"{base}.tsx",
            f"{base}.ts",
            f"{base}.jsx",
            f"{base}.js",
            f"{base}/index.tsx",
            f"{base}/index.ts",
        ]
        for candidate in candidates:
            if candidate in known_files:
                return candidate
        return ""

    @staticmethod
    def _route_paths_for(page_file: str, routes: dict[str, list[str]]) -> list[str]:
        if page_file in routes:
            return routes[page_file]
        current = Path(page_file)
        for parent in current.parents:
            for name in ("index.tsx", "index.ts"):
                candidate = str(parent / name).replace("\\", "/")
                if candidate in routes:
                    return routes[candidate]
        return []

    def _endpoint_id_for(
        self,
        entry: dict[str, Any],
        lookup: dict[tuple[str, ...], str],
    ) -> str:
        domain = entry["domain"]
        cls = entry["class"]
        method = entry["method"]
        for key in (
            (domain, cls, method),
            (domain, "", method),
            (domain, method),
            (method,),
        ):
            if key in lookup:
                return lookup[key]
        return ""

    @staticmethod
    def _build_endpoint_lookup(
        endpoints: dict[str, dict[str, Any]]
    ) -> dict[tuple[str, ...], str]:
        lookup: dict[tuple[str, ...], str] = {}
        global_ops: dict[str, list[str]] = {}
        domain_ops: dict[tuple[str, str], list[str]] = {}
        for endpoint in endpoints.values():
            endpoint_id = endpoint["id"]
            domain = endpoint["domain"]
            operation_id = endpoint["operationId"]
            service_name = endpoint["serviceName"]
            method = endpoint["method"]
            if operation_id:
                lookup[(domain, service_name, operation_id)] = endpoint_id
                lookup[(domain, "", operation_id)] = endpoint_id
                domain_ops.setdefault((domain, operation_id), []).append(endpoint_id)
                global_ops.setdefault(operation_id, []).append(endpoint_id)
            # A literal endpoint without operationId is still addressable by
            # domain + method when it is unique.
            if not operation_id:
                domain_ops.setdefault((domain, method), []).append(endpoint_id)
        for (domain, operation), ids in domain_ops.items():
            unique = sorted(set(ids))
            if len(unique) == 1 and (domain, operation) not in lookup:
                lookup[(domain, operation)] = unique[0]
        for operation, ids in global_ops.items():
            unique = sorted(set(ids))
            if len(unique) == 1:
                lookup[(operation,)] = unique[0]
        return lookup

    # ------------------------------------------------------------------ search
    def search(
        self,
        project_id: str,
        query: str = "",
        method: str | None = None,
        limit: int = 100,
        with_pages: bool = True,
    ) -> dict[str, Any]:
        clauses = ["project_id = ?"]
        params: list[Any] = [project_id]
        query, query_method = self._normalize_query(query)
        if query_method:
            method = query_method
        if query:
            like = f"%{query}%"
            clauses.append(
                "(path LIKE ? OR summary LIKE ? OR operation_id LIKE ? OR tags LIKE ?)"
            )
            params.extend([like, like, like, like])
        if method:
            clauses.append("method = ?")
            params.append(method.upper())
        if with_pages:
            clauses.append(
                "EXISTS (SELECT 1 FROM kb_api_pages p WHERE p.endpoint_id = e.id)"
            )
        params.append(max(1, min(int(limit), 500)))
        with self._lock, self._db() as connection:
            rows = connection.execute(
                f"""
                SELECT e.*,
                    (SELECT COUNT(*) FROM kb_api_pages p
                     WHERE p.endpoint_id = e.id) AS page_count
                FROM kb_api_endpoints e
                WHERE {' AND '.join(clauses)}
                ORDER BY page_count DESC, path, method
                LIMIT ?
                """,
                params,
            ).fetchall()
            endpoint_ids = [row["id"] for row in rows]
            pages: dict[str, list[dict[str, Any]]] = {}
            if endpoint_ids:
                placeholders = ", ".join("?" for _ in endpoint_ids)
                page_rows = connection.execute(
                    f"""
                    SELECT * FROM kb_api_pages
                    WHERE endpoint_id IN ({placeholders})
                    ORDER BY app, page_file
                    """,
                    endpoint_ids,
                ).fetchall()
                for page in page_rows:
                    pages.setdefault(page["endpoint_id"], []).append(
                        {
                            "app": page["app"],
                            "pageFile": page["page_file"],
                            "routePath": page["route_path"],
                            "confidence": page["confidence"],
                            "evidence": page["evidence"],
                        }
                    )
        items = []
        for row in rows:
            items.append(
                {
                    "id": row["id"],
                    "domain": row["domain"],
                    "method": row["method"],
                    "path": row["path"],
                    "operationId": row["operation_id"],
                    "summary": row["summary"],
                    "tags": row["tags"],
                    "serviceFile": row["service_file"],
                    "serviceName": row["service_name"],
                    "pageCount": row["page_count"],
                    "pages": pages.get(row["id"], []),
                }
            )
        return {"query": query, "count": len(items), "endpoints": items}

    @staticmethod
    def _query_variants(query: str) -> list[str]:
        value = (query or "").strip()
        if "://" in value:
            try:
                value = urlsplit(value).path
            except ValueError:
                pass
        value = value.split("?", 1)[0]
        result = [value]
        stripped = value
        for prefix in ("/bw-api", "/api"):
            if stripped.startswith(prefix + "/"):
                stripped = stripped[len(prefix) :]
                result.append(stripped)
                break
        parts = [part for part in stripped.split("/") if part]
        for index in range(1, min(4, len(parts))):
            result.append("/" + "/".join(parts[index:]))
        return list(dict.fromkeys(item for item in result if item))

    def lookup(
        self,
        project_id: str,
        query: str,
        method: str | None = None,
        limit: int = 20,
        with_pages: bool = True,
    ) -> dict[str, Any]:
        """Lookup with gateway-prefix fallback (``/api/base/...`` -> ``/...``)."""

        for candidate in self._query_variants(query):
            result = self.search(
                project_id,
                candidate,
                method=method,
                limit=limit,
                with_pages=with_pages,
            )
            if result["endpoints"]:
                result["query"] = query
                result["matchedQuery"] = candidate
                return result
        return {"query": query, "count": 0, "endpoints": []}

    def endpoints_for_page(
        self, project_id: str, page_file: str, limit: int = 100
    ) -> dict[str, Any]:
        page_file = str(page_file or "").strip().replace("\\", "/").lstrip("/")
        if page_file.startswith("./"):
            page_file = page_file[2:]
        if not page_file:
            return {"count": 0, "endpoints": []}
        limit = max(1, min(int(limit), 500))
        suffix = f"%/{page_file}"
        with self._lock, self._db() as connection:
            rows = connection.execute(
                """
                SELECT DISTINCT e.* FROM kb_api_endpoints e
                JOIN kb_api_pages p
                  ON p.endpoint_id = e.id AND p.project_id = e.project_id
                WHERE e.project_id = ? AND (p.page_file = ? OR p.page_file LIKE ?)
                ORDER BY e.path, e.method
                LIMIT ?
                """,
                (project_id, page_file, suffix, limit),
            ).fetchall()
            items = self._endpoint_items(connection, rows)
        return {"pageFile": page_file, "count": len(items), "endpoints": items}

    def endpoints_for_service(
        self, project_id: str, service: str, limit: int = 200
    ) -> dict[str, Any]:
        service = str(service or "").strip()
        if not service:
            return {"count": 0, "endpoints": []}
        limit = max(1, min(int(limit), 500))
        like = f"%{service}%"
        with self._lock, self._db() as connection:
            rows = connection.execute(
                """
                SELECT e.* FROM kb_api_endpoints e
                WHERE e.project_id = ?
                  AND (e.service_file LIKE ? OR e.service_name LIKE ?)
                ORDER BY e.path, e.method
                LIMIT ?
                """,
                (project_id, like, like, limit),
            ).fetchall()
            items = self._endpoint_items(connection, rows)
        return {"service": service, "count": len(items), "endpoints": items}

    @staticmethod
    def _endpoint_items(
        connection: sqlite3.Connection, rows: list[sqlite3.Row]
    ) -> list[dict[str, Any]]:
        endpoint_ids = [row["id"] for row in rows]
        pages: dict[str, list[dict[str, Any]]] = {}
        if endpoint_ids:
            placeholders = ", ".join("?" for _ in endpoint_ids)
            page_rows = connection.execute(
                f"""
                SELECT * FROM kb_api_pages
                WHERE endpoint_id IN ({placeholders})
                ORDER BY app, page_file
                """,
                endpoint_ids,
            ).fetchall()
            for page in page_rows:
                pages.setdefault(page["endpoint_id"], []).append(
                    {
                        "app": page["app"],
                        "pageFile": page["page_file"],
                        "routePath": page["route_path"],
                        "confidence": page["confidence"],
                        "evidence": page["evidence"],
                    }
                )
        return [
            {
                "id": row["id"],
                "domain": row["domain"],
                "method": row["method"],
                "path": row["path"],
                "operationId": row["operation_id"],
                "summary": row["summary"],
                "tags": row["tags"],
                "serviceFile": row["service_file"],
                "serviceName": row["service_name"],
                "pageCount": len(pages.get(row["id"], [])),
                "pages": pages.get(row["id"], []),
            }
            for row in rows
        ]

    # ------------------------------------------------------------------- stats
    @staticmethod
    def _normalize_query(query: str) -> tuple[str, str | None]:
        value = (query or "").strip()
        method: str | None = None
        parts = value.split(None, 1)
        if len(parts) == 2 and parts[0].upper() in HTTP_METHODS:
            method = parts[0].upper()
            value = parts[1].strip()
        if "://" in value:
            value = urlsplit(value).path or value
        if "?" in value:
            value = value.split("?", 1)[0]
        for prefix in ("/bw-api/", "/api/"):
            if prefix in value:
                value = "/" + value.split(prefix, 1)[1]
                break
        return value, method

    def stats(self, project_id: str) -> dict[str, Any]:
        with self._lock, self._db() as connection:
            endpoints = connection.execute(
                "SELECT COUNT(*) FROM kb_api_endpoints WHERE project_id = ?",
                (project_id,),
            ).fetchone()[0]
            mapped_endpoints = connection.execute(
                "SELECT COUNT(DISTINCT endpoint_id) FROM kb_api_pages "
                "WHERE project_id = ?",
                (project_id,),
            ).fetchone()[0]
            edges = connection.execute(
                "SELECT COUNT(*) FROM kb_api_pages WHERE project_id = ?",
                (project_id,),
            ).fetchone()[0]
            pages = connection.execute(
                "SELECT COUNT(DISTINCT page_file) FROM kb_api_pages WHERE project_id = ?",
                (project_id,),
            ).fetchone()[0]
            last = connection.execute(
                """
                SELECT * FROM kb_api_scan_runs
                WHERE project_id = ?
                ORDER BY started_at DESC LIMIT 1
                """,
                (project_id,),
            ).fetchone()
        return {
            "projectId": project_id,
            "endpoints": endpoints,
            "mappedEndpoints": mapped_endpoints,
            "edges": edges,
            "pages": pages,
            "lastRun": (
                {
                    "id": last["id"],
                    "status": last["status"],
                    "stats": self._json(last["stats_json"]),
                    "error": last["error"],
                    "startedAt": last["started_at"],
                    "finishedAt": last["finished_at"],
                }
                if last
                else None
            ),
        }

    @staticmethod
    def _json(value: Any) -> dict[str, Any]:
        try:
            data = json.loads(value or "{}")
            return data if isinstance(data, dict) else {}
        except (TypeError, json.JSONDecodeError):
            return {}

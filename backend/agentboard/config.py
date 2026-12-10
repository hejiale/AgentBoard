"""Local settings, paths and token handling.

The data dir is resolved as ``AGENTBOARD_HOME`` → ``launcher.json`` →
``D:\\AgentBoardData`` (when D: exists) → ``%LOCALAPPDATA%\\AgentBoard``.
The OpenCode config directory is discovered at runtime through the CLI, never
hard-coded.
"""

from __future__ import annotations

import json
import logging
import os
import secrets
import sys
import threading
from datetime import datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

APP_NAME = "AgentBoard"
DEFAULT_PORT = 8787


def _local_app_base() -> Path | None:
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
    return Path(base) if base else None


def _default_home() -> Path:
    """Prefer D:\\AgentBoardData when D: exists, then LOCALAPPDATA."""
    candidates: list[Path] = []
    if Path("D:/").is_dir():
        candidates.append(Path("D:/AgentBoardData"))
    base = _local_app_base()
    if base:
        candidates.append(base / APP_NAME)
    candidates.append(Path.home() / f".{APP_NAME.lower()}")
    for candidate in candidates:
        try:
            candidate.mkdir(parents=True, exist_ok=True)
            return candidate
        except OSError:
            continue
    return candidates[-1]


def launcher_config_path() -> Path:
    """Pointer file kept outside the data dir so the data dir can move."""
    base = _local_app_base()
    root = base / APP_NAME if base else Path.home() / f".{APP_NAME.lower()}"
    return root / "launcher.json"


def read_launcher_home() -> str:
    path = launcher_config_path()
    if not path.is_file():
        return ""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return ""
    if not isinstance(data, dict):
        return ""
    return str(data.get("home") or "").strip()


def write_launcher_home(home: str | Path) -> Path:
    path = launcher_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    data: dict[str, Any] = {}
    if path.is_file():
        try:
            stored = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(stored, dict):
                data = stored
        except (OSError, json.JSONDecodeError):
            pass
    data["home"] = str(Path(home).expanduser().resolve())
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return path


def _merge(base: dict[str, Any], patch: dict[str, Any]) -> dict[str, Any]:
    result = dict(base)
    for key, value in patch.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _merge(result[key], value)
        else:
            result[key] = value
    return result


class Settings:
    """Mutable local settings persisted as JSON."""

    def __init__(self, home: str | Path | None = None) -> None:
        if home:
            raw_home = home
            self.home_source = "explicit"
        elif os.environ.get("AGENTBOARD_HOME"):
            raw_home = os.environ["AGENTBOARD_HOME"]
            self.home_source = "env"
        else:
            launcher_home = read_launcher_home()
            if launcher_home:
                raw_home = launcher_home
                self.home_source = "launcher"
            else:
                raw_home = _default_home()
                self.home_source = "default"
        self.home = Path(raw_home).expanduser().resolve()
        self._lock = threading.RLock()

        self.launcher_path = launcher_config_path()
        self.config_path = self.home / "config.json"
        self.token_path = self.home / "token"
        self.manifest_path = self.home / "manifest.json"
        self.backups_dir = self.home / "backups"
        self.shots_dir = self.home / "shots"
        self.profile_dir = self.home / "browser-profile"
        self.logs_dir = self.home / "logs"
        self.tests_dir = self.home / "tests"
        self.db_path = self.home / "agentboard.db"

        for folder in (
            self.home,
            self.backups_dir,
            self.shots_dir,
            self.profile_dir,
            self.logs_dir,
            self.tests_dir,
        ):
            folder.mkdir(parents=True, exist_ok=True)

        self.token = self._load_or_create_token()
        self._data = self._load_config()
        if getattr(self, "_projects_need_save", False):
            self.save()

    # ------------------------------------------------------------------ load
    def _load_or_create_token(self) -> str:
        with self._lock:
            if self.token_path.exists():
                token = self.token_path.read_text(encoding="utf-8").strip()
                if len(token) >= 16:
                    return token
            token = secrets.token_urlsafe(32)
            self.token_path.write_text(token, encoding="utf-8")
            return token

    def _defaults(self) -> dict[str, Any]:
        return {
            "projectRoot": "",
            "projects": [],
            "activeProjectId": "",
            "opencodeConfigDir": "",
            "generationModel": "",
            "browser": {
                "port": 9333,
                "viewport": {"width": 1280, "height": 800},
            },
        }

    def _normalise_projects(self, data: dict[str, Any]) -> tuple[dict[str, Any], bool]:
        changed = False
        raw_projects = data.get("projects")
        items = raw_projects if isinstance(raw_projects, list) else []
        cleaned: list[dict[str, str]] = []
        seen: set[str] = set()
        for item in items:
            if isinstance(item, str):
                item = {"path": item}
            if not isinstance(item, dict):
                changed = True
                continue
            raw_path = str(item.get("path") or "").strip()
            if not raw_path:
                changed = True
                continue
            path = str(Path(raw_path).expanduser().resolve())
            key = os.path.normcase(path)
            if key in seen:
                changed = True
                continue
            seen.add(key)
            project_id = str(item.get("id") or "").strip()
            name = str(item.get("name") or "").strip()
            added_at = str(item.get("addedAt") or "").strip()
            if not project_id:
                project_id = f"p-{secrets.token_hex(4)}"
                changed = True
            if not name:
                name = Path(path).name or path
                changed = True
            if not added_at:
                added_at = datetime.now().isoformat(timespec="seconds")
                changed = True
            cleaned.append(
                {"id": project_id, "name": name, "path": path, "addedAt": added_at}
            )

        legacy = str(data.get("projectRoot") or "").strip()
        if not cleaned and legacy:
            path = str(Path(legacy).expanduser().resolve())
            cleaned.append(
                {
                    "id": f"p-{secrets.token_hex(4)}",
                    "name": Path(path).name or path,
                    "path": path,
                    "addedAt": datetime.now().isoformat(timespec="seconds"),
                }
            )
            changed = True

        active = str(data.get("activeProjectId") or "").strip()
        ids = {item["id"] for item in cleaned}
        if active not in ids:
            active = cleaned[0]["id"] if cleaned else ""
            changed = True

        if data.get("projects") != cleaned:
            changed = True
        if data.get("activeProjectId") != active:
            changed = True
        data["projects"] = cleaned
        data["activeProjectId"] = active
        if data.get("projectRoot"):
            data["projectRoot"] = ""
            changed = True
        return data, changed

    def _load_config(self) -> dict[str, Any]:
        data = self._defaults()
        if self.config_path.exists():
            try:
                stored = json.loads(self.config_path.read_text(encoding="utf-8"))
                if isinstance(stored, dict):
                    data = _merge(data, stored)
            except (OSError, json.JSONDecodeError):
                pass
        data, changed = self._normalise_projects(data)
        self._projects_need_save = changed
        return data

    # ------------------------------------------------------------------ save
    def save(self) -> None:
        with self._lock:
            self.config_path.write_text(
                json.dumps(self._data, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )

    def update(self, patch: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            self._data = _merge(self._data, patch)
            self._data, _ = self._normalise_projects(self._data)
            self.save()
            return json.loads(json.dumps(self._data))

    # ------------------------------------------------------------- accessors
    @property
    def data(self) -> dict[str, Any]:
        with self._lock:
            return json.loads(json.dumps(self._data))

    @property
    def projects(self) -> list[dict[str, str]]:
        with self._lock:
            return json.loads(json.dumps(self._data.get("projects") or []))

    @property
    def active_project(self) -> dict[str, str] | None:
        with self._lock:
            active_id = str(self._data.get("activeProjectId") or "")
            for project in self._data.get("projects") or []:
                if project.get("id") == active_id:
                    return dict(project)
            return None

    @property
    def active_project_id(self) -> str:
        project = self.active_project
        return project["id"] if project else ""

    def project_by_id(self, project_id: str | None) -> dict[str, str] | None:
        if not project_id:
            return self.active_project
        with self._lock:
            for project in self._data.get("projects") or []:
                if project.get("id") == project_id:
                    return dict(project)
            return None

    def projects_with_status(self) -> list[dict[str, Any]]:
        result: list[dict[str, Any]] = []
        active = self.active_project_id
        for project in self.projects:
            item = dict(project)
            item["exists"] = Path(project["path"]).is_dir()
            item["active"] = project["id"] == active
            result.append(item)
        # Keep the current project at the top of the list.
        result.sort(key=lambda item: not item["active"])
        return result

    def add_project(self, path: str, name: str | None = None) -> dict[str, Any]:
        resolved = Path(path).expanduser().resolve()
        if not resolved.is_dir():
            raise ValueError(f"项目目录不存在：{resolved}")
        key = os.path.normcase(str(resolved))
        with self._lock:
            for project in self._data.get("projects") or []:
                if os.path.normcase(str(Path(project["path"]).resolve())) == key:
                    raise ValueError(f"项目目录已存在：{resolved}")
            project = {
                "id": f"p-{secrets.token_hex(4)}",
                "name": (name or "").strip() or resolved.name or str(resolved),
                "path": str(resolved),
                "addedAt": datetime.now().isoformat(timespec="seconds"),
            }
            self._data.setdefault("projects", []).append(project)
            if not self._data.get("activeProjectId"):
                self._data["activeProjectId"] = project["id"]
            self.save()
            return project

    def update_project(
        self, project_id: str, *, name: str | None = None, path: str | None = None
    ) -> dict[str, Any]:
        with self._lock:
            projects = self._data.setdefault("projects", [])
            project = next((item for item in projects if item.get("id") == project_id), None)
            if project is None:
                raise ValueError("项目不存在")
            if path is not None:
                resolved = Path(path).expanduser().resolve()
                if not resolved.is_dir():
                    raise ValueError(f"项目目录不存在：{resolved}")
                key = os.path.normcase(str(resolved))
                for other in projects:
                    if other["id"] == project_id:
                        continue
                    if os.path.normcase(str(Path(other["path"]).resolve())) == key:
                        raise ValueError(f"项目目录已存在：{resolved}")
                project["path"] = str(resolved)
                if not (name or "").strip() and not str(project.get("name") or "").strip():
                    project["name"] = resolved.name or str(resolved)
            if name is not None and name.strip():
                project["name"] = name.strip()
            self.save()
            return dict(project)

    def remove_project(self, project_id: str) -> None:
        with self._lock:
            projects = self._data.setdefault("projects", [])
            project = next((item for item in projects if item.get("id") == project_id), None)
            if project is None:
                raise ValueError("项目不存在")
            projects.remove(project)
            if self._data.get("activeProjectId") == project_id:
                self._data["activeProjectId"] = projects[0]["id"] if projects else ""
            self.save()

    def set_active_project(self, project_id: str) -> dict[str, Any]:
        with self._lock:
            project = next(
                (item for item in self._data.get("projects") or [] if item.get("id") == project_id),
                None,
            )
            if project is None:
                raise ValueError("项目不存在")
            self._data["activeProjectId"] = project_id
            self.save()
            return dict(project)

    @property
    def reference_root(self) -> Path | None:
        """Active project directory, kept as the legacy single-project accessor."""
        project = self.active_project
        return Path(project["path"]) if project else None

    @property
    def opencode_config_override(self) -> Path | None:
        raw = (self._data.get("opencodeConfigDir") or "").strip()
        return Path(raw).expanduser() if raw else None

    @property
    def generation_model(self) -> str:
        """Model used by AI generation jobs; empty means OpenCode default."""

        with self._lock:
            return str(self._data.get("generationModel") or "").strip()

    @property
    def browser(self) -> dict[str, Any]:
        return dict(self._data.get("browser") or {})

    @property
    def browser_port(self) -> int:
        try:
            return int(self.browser.get("port") or 9333)
        except (TypeError, ValueError):
            return 9333


def setup_logging(settings: Settings) -> None:
    """Configure file + stderr logging once per process.

    Kept here (instead of ``main``) so ``uvicorn --reload`` workers also log to
    the data dir, not only the parent reloader process.
    """
    root = logging.getLogger()
    target = (settings.logs_dir / "agentboard.log").resolve()
    for handler in root.handlers:
        base = getattr(handler, "baseFilename", None)
        if base and Path(base).resolve() == target:
            return
    root.setLevel(logging.INFO)
    formatter = logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s")
    file_handler = RotatingFileHandler(
        target,
        maxBytes=2_000_000,
        backupCount=3,
        encoding="utf-8",
    )
    file_handler.setFormatter(formatter)
    root.addHandler(file_handler)
    if sys.stderr is not None:
        stream_handler = logging.StreamHandler(sys.stderr)
        stream_handler.setFormatter(formatter)
        root.addHandler(stream_handler)

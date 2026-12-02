"""Snapshot-based backups and the ownership manifest.

Every write AgentBoard performs is preceded by a snapshot. Rolling back restores
files byte-for-byte and deletes files that did not exist before.
"""

from __future__ import annotations

import json
import secrets
import shutil
import threading
from collections.abc import Iterable
from datetime import datetime
from pathlib import Path
from typing import Any

from agentboard.config import Settings


class BackupStore:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.path = settings.manifest_path
        self._lock = threading.RLock()

    # ------------------------------------------------------------------ io
    def _load(self) -> dict[str, Any]:
        if not self.path.exists():
            return {"version": 1, "backups": [], "owned": {"global": [], "project": []}}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            data = {}
        data.setdefault("version", 1)
        data.setdefault("backups", [])
        data.setdefault("owned", {"global": [], "project": []})
        data["owned"].setdefault("global", [])
        data["owned"].setdefault("project", [])
        return data

    def _save(self, data: dict[str, Any]) -> None:
        self.path.write_text(
            json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )

    # ------------------------------------------------------------- snapshots
    def snapshot(
        self,
        paths: Iterable[Path],
        op: str,
        label: str,
        *,
        owned_key: tuple[str, str] | None = None,
    ) -> dict[str, Any]:
        paths = [Path(p) for p in paths]
        with self._lock:
            data = self._load()
            backup_id = f"{datetime.now():%Y%m%d-%H%M%S}-{op}-{secrets.token_hex(2)}"
            folder = self.settings.backups_dir / backup_id
            files: list[dict[str, Any]] = []
            for index, path in enumerate(paths):
                record = {"path": str(path), "existed": path.exists(), "snapshot": None}
                if path.exists() and path.is_file():
                    folder.mkdir(parents=True, exist_ok=True)
                    target = folder / f"{index:02d}-{path.name}"
                    shutil.copy2(path, target)
                    record["snapshot"] = str(target)
                files.append(record)

            entry = {
                "id": backup_id,
                "createdAt": datetime.now().isoformat(timespec="seconds"),
                "op": op,
                "label": label,
                "files": files,
            }
            data["backups"].insert(0, entry)
            if owned_key:
                scope, agent_id = owned_key
                key = f"{scope}:{agent_id}"
                if key not in data["owned"][scope]:
                    data["owned"][scope].append(key)
            self._prune(data)
            self._save(data)
            return entry

    def _prune(self, data: dict[str, Any]) -> None:
        keep = 200
        removed = data["backups"][keep:]
        data["backups"] = data["backups"][:keep]
        for entry in removed:
            shutil.rmtree(self.settings.backups_dir / entry["id"], ignore_errors=True)

    def list(self) -> list[dict[str, Any]]:
        with self._lock:
            return self._load()["backups"]

    def get(self, backup_id: str) -> dict[str, Any] | None:
        for entry in self.list():
            if entry["id"] == backup_id:
                return entry
        return None

    def register(
        self,
        files: Iterable[dict[str, Any]],
        op: str,
        label: str,
        *,
        owned_key: tuple[str, str] | None = None,
    ) -> dict[str, Any]:
        """Register an existing backup directory in the manifest.

        Used by sync / skill-delete flows that already keep their own copies
        under ``migrations/`` or ``skill-backups/``.
        """
        with self._lock:
            data = self._load()
            backup_id = f"{datetime.now():%Y%m%d-%H%M%S}-{op}-{secrets.token_hex(2)}"
            normalized: list[dict[str, Any]] = []
            for record in files:
                path = str(record.get("path") or "")
                if not path:
                    continue
                snapshot = record.get("snapshot")
                normalized.append(
                    {
                        "path": path,
                        "existed": bool(record.get("existed")),
                        "snapshot": str(snapshot) if snapshot else None,
                    }
                )
            entry = {
                "id": backup_id,
                "createdAt": datetime.now().isoformat(timespec="seconds"),
                "op": op,
                "label": label,
                "files": normalized,
            }
            data["backups"].insert(0, entry)
            if owned_key:
                scope, agent_id = owned_key
                key = f"{scope}:{agent_id}"
                if key not in data["owned"][scope]:
                    data["owned"][scope].append(key)
            self._prune(data)
            self._save(data)
            return entry

    def rollback(self, backup_id: str) -> dict[str, Any]:
        with self._lock:
            data = self._load()
            entry = next((e for e in data["backups"] if e["id"] == backup_id), None)
            if entry is None:
                raise ValueError("备份不存在")

            restored: list[str] = []
            for record in entry["files"]:
                path = Path(record["path"])
                snapshot = record.get("snapshot")
                if record.get("existed") and snapshot and Path(snapshot).exists():
                    path.parent.mkdir(parents=True, exist_ok=True)
                    if Path(snapshot).is_dir():
                        if path.exists():
                            if path.is_dir():
                                shutil.rmtree(path, ignore_errors=True)
                            else:
                                path.unlink()
                        shutil.copytree(snapshot, path)
                    else:
                        if path.is_dir():
                            shutil.rmtree(path, ignore_errors=True)
                        shutil.copy2(snapshot, path)
                    restored.append(str(path))
                elif not record.get("existed") and path.exists():
                    if path.is_dir():
                        shutil.rmtree(path, ignore_errors=True)
                    else:
                        path.unlink()
                    restored.append(str(path))

            entry["rolledBackAt"] = datetime.now().isoformat(timespec="seconds")
            self._save(data)
            return {"ok": True, "id": backup_id, "restored": restored}

    # --------------------------------------------------------------- owned
    def mark_owned(self, scope: str, agent_id: str) -> None:
        with self._lock:
            data = self._load()
            key = f"{scope}:{agent_id}"
            if key not in data["owned"].setdefault(scope, []):
                data["owned"][scope].append(key)
                self._save(data)

    def unmark_owned(self, scope: str, agent_id: str) -> None:
        with self._lock:
            data = self._load()
            key = f"{scope}:{agent_id}"
            if key in data["owned"].setdefault(scope, []):
                data["owned"][scope].remove(key)
                self._save(data)

    def owned(self) -> dict[str, list[str]]:
        with self._lock:
            return self._load()["owned"]
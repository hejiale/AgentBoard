"""Create a compact, local-only backup archive.

The archive intentionally excludes browser profiles, screenshots, logs, test
artifacts and the API token. It keeps the data needed to restore AgentBoard
configuration, knowledge, project Agents and global OpenCode config.
"""

from __future__ import annotations

import json
import sqlite3
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any

from agentboard.config import Settings


def _add_file(archive: zipfile.ZipFile, path: Path, arcname: str) -> None:
    if path.is_file():
        archive.write(path, arcname)


def _add_tree(archive: zipfile.ZipFile, root: Path, prefix: str) -> None:
    if not root.is_dir():
        return
    for path in sorted(root.rglob("*")):
        if path.is_file():
            archive.write(path, f"{prefix}/{path.relative_to(root).as_posix()}")


def _add_sqlite(
    archive: zipfile.ZipFile,
    source_path: Path,
    arcname: str,
    temp_dir: Path,
) -> None:
    if not source_path.is_file():
        return
    target = temp_dir / "agentboard.db"
    source = sqlite3.connect(source_path, timeout=15)
    destination = sqlite3.connect(target)
    try:
        source.backup(destination)
    finally:
        destination.close()
        source.close()
    archive.write(target, arcname)


def create_backup_zip(
    settings: Settings,
    config_dir: Path,
) -> tuple[Path, Path]:
    """Return ``(archive_path, temp_root)``; caller removes temp_root later."""

    temp_root = Path(tempfile.mkdtemp(prefix="agentboard-export-"))
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    archive_path = temp_root / f"agentboard-backup-{stamp}.zip"

    with zipfile.ZipFile(archive_path, "w", zipfile.ZIP_DEFLATED) as archive:
        for name in (
            "config.json",
            "manifest.json",
            "agent-routes.json",
            "project-overlay.json",
        ):
            _add_file(archive, settings.home / name, f"data/{name}")

        _add_sqlite(
            archive,
            settings.db_path,
            "data/agentboard.db",
            temp_root,
        )
        _add_tree(archive, settings.home / "projects", "data/projects")

        for name in ("agents", "skills", "commands", "plugins"):
            _add_tree(archive, config_dir / name, f"opencode/{name}")
        for name in ("opencode.jsonc", "opencode.json"):
            _add_file(archive, config_dir / name, f"opencode/{name}")

        metadata: dict[str, Any] = {
            "createdAt": datetime.now().isoformat(timespec="seconds"),
            "dataDir": str(settings.home),
            "configDir": str(config_dir),
            "note": (
                "AgentBoard local backup. Excludes token, browser profile, "
                "screenshots, logs, test artifacts and backups."
            ),
        }
        archive.writestr(
            "backup.json",
            json.dumps(metadata, ensure_ascii=False, indent=2) + "\n",
        )

    return archive_path, temp_root
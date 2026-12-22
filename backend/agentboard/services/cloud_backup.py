"""Push a snapshot of local Agents and Skills to the cloud backup repository.

The snapshot contains the global OpenCode ``agents`` / ``skills`` directories and
the project-level copies kept in the AgentBoard data directory.  A fresh work
tree is built for every push so the remote repository always mirrors the latest
local state.  Sensitive files (tokens, ``.env`` files, logs) are never copied.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any

from agentboard.config import Settings

DEFAULT_REMOTE = "https://github.com/hejiale/agentBackup"
REMOTE_ENV = "AGENTBOARD_BACKUP_REMOTE"

SKIP_DIRS = {
    ".git",
    ".github",
    "node_modules",
    "__pycache__",
    ".venv",
    "venv",
    "dist",
    "build",
}
SKIP_FILES = {".DS_Store", "token"}
SKIP_SUFFIXES = {".pyc", ".pyo", ".log"}
GIT_USER_NAME = "AgentBoard"
GIT_USER_EMAIL = "agentboard@users.noreply.github.com"

_BRANCH_RE = re.compile(r"^ref:\s+refs/heads/(\S+)\s+HEAD$", re.MULTILINE)


def backup_remote(remote: str | None = None) -> str:
    value = (
        remote
        or os.environ.get(REMOTE_ENV, "").strip()
        or DEFAULT_REMOTE
    )
    return value.strip().rstrip("/") or DEFAULT_REMOTE


def _skip_file(name: str) -> bool:
    if name in SKIP_FILES:
        return True
    if name == ".env" or (
        name.startswith(".env.") and not name.endswith((".example", ".sample"))
    ):
        return True
    return any(name.endswith(suffix) for suffix in SKIP_SUFFIXES)


def _copy_tree(source: Path, target: Path) -> int:
    """Copy ``source`` into ``target`` with exclusions; return file count."""

    if not source.is_dir():
        return 0
    count = 0
    for root, dirs, files in os.walk(source, followlinks=False):
        root_path = Path(root)
        dirs[:] = sorted(
            name
            for name in dirs
            if name not in SKIP_DIRS and not (root_path / name).is_symlink()
        )
        relative = root_path.relative_to(source)
        target_root = target / relative
        for name in sorted(files):
            if _skip_file(name):
                continue
            file_path = root_path / name
            if not file_path.is_file() or file_path.is_symlink():
                continue
            target_root.mkdir(parents=True, exist_ok=True)
            shutil.copy2(file_path, target_root / name)
            count += 1
    return count


def _count_markdown(root: Path) -> int:
    if not root.is_dir():
        return 0
    return sum(1 for path in root.rglob("*.md") if path.is_file())


def _count_skills(root: Path) -> int:
    if not root.is_dir():
        return 0
    return sum(1 for path in root.rglob("SKILL.md") if path.is_file())


def _project_dirs(settings: Settings) -> list[dict[str, str]]:
    registered = {str(item.get("id")): item for item in settings.projects}
    roots = settings.home / "projects"
    ids = [str(item.get("id")) for item in settings.projects if item.get("id")]
    if roots.is_dir():
        for child in sorted(roots.iterdir()):
            if child.is_dir() and child.name not in registered and child.name not in ids:
                ids.append(child.name)
    result: list[dict[str, str]] = []
    for project_id in ids:
        info = registered.get(project_id) or {}
        result.append(
            {
                "id": project_id,
                "name": str(info.get("name") or project_id),
            }
        )
    return result


def _build_snapshot(
    settings: Settings, config_dir: Path, staging: Path
) -> dict[str, Any]:
    global_agents = staging / "agents"
    global_skills = staging / "skills"
    global_agent_files = _copy_tree(config_dir / "agents", global_agents)
    global_skill_files = _copy_tree(config_dir / "skills", global_skills)

    project_entries: list[dict[str, Any]] = []
    total_files = global_agent_files + global_skill_files
    for project in _project_dirs(settings):
        project_id = project["id"]
        source_root = settings.home / "projects" / project_id
        target_root = staging / "projects" / project_id
        agents_dir = target_root / "agents"
        skills_dir = target_root / "skills"
        agent_files = _copy_tree(source_root / "agents", agents_dir)
        skill_files = _copy_tree(source_root / "skills", skills_dir)
        total_files += agent_files + skill_files
        project_entries.append(
            {
                "id": project_id,
                "name": project["name"],
                "agents": _count_markdown(agents_dir),
                "skills": _count_skills(skills_dir),
                "files": agent_files + skill_files,
            }
        )

    counts = {
        "agents": _count_markdown(global_agents)
        + sum(item["agents"] for item in project_entries),
        "skills": _count_skills(global_skills)
        + sum(item["skills"] for item in project_entries),
        "projects": len(project_entries),
        "files": total_files,
    }
    metadata = {
        "tool": "AgentBoard",
        "kind": "agents-skills-backup",
        "counts": counts,
        "projects": project_entries,
        "note": (
            "Generated by AgentBoard Agents page cloud backup. "
            "Excludes tokens, .env files, logs, build artifacts and backups."
        ),
    }
    (staging / "manifest.json").write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    (staging / "README.md").write_text(
        "# AgentBoard Cloud Backup\n\n"
        "This repository is generated by AgentBoard's Agents page "
        "「云端备份」 action.\n\n"
        f"- Agents: {counts['agents']}\n"
        f"- Skills: {counts['skills']}\n"
        f"- Projects: {counts['projects']}\n\n"
        "## Layout\n\n"
        "- `agents/`: global OpenCode Agents (Markdown + `.agentboard.json` profiles)\n"
        "- `skills/`: global OpenCode Skills\n"
        "- `projects/<projectId>/agents/`: project-level Agents\n"
        "- `projects/<projectId>/skills/`: project-level Skills\n"
        "- `manifest.json`: snapshot metadata and project mapping\n\n"
        "Do not edit files here manually; use AgentBoard to restore or update them.\n",
        encoding="utf-8",
        newline="\n",
    )
    return {"metadata": metadata, "counts": counts}


def _run_git(
    args: list[str],
    cwd: Path,
    *,
    timeout: int,
    check: bool = True,
) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
    try:
        result = subprocess.run(
            ["git", *args],
            cwd=str(cwd),
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
    except FileNotFoundError as exc:
        raise ValueError("未找到 git 命令，请先安装 Git 并加入 PATH") from exc
    except subprocess.TimeoutExpired as exc:
        raise ValueError("云端备份超时，请检查网络或 GitHub 凭据后重试") from exc
    if check and result.returncode != 0:
        detail = (result.stderr or result.stdout or "").strip()
        if len(detail) > 600:
            detail = detail[:600] + "..."
        raise ValueError(f"Git 操作失败：{detail or '未知错误'}")
    return result


def _clear_worktree(root: Path) -> None:
    for child in root.iterdir():
        if child.name == ".git":
            continue
        if child.is_dir() and not child.is_symlink():
            shutil.rmtree(child, ignore_errors=True)
        else:
            child.unlink(missing_ok=True)


def _copy_staging_into(staging: Path, workdir: Path) -> None:
    for child in staging.iterdir():
        source = child
        target = workdir / child.name
        if source.is_dir():
            shutil.copytree(source, target, dirs_exist_ok=True)
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)


def push_agents_skills_backup(
    settings: Settings,
    config_dir: Path,
    *,
    remote: str | None = None,
    timeout: int = 120,
) -> dict[str, Any]:
    """Snapshot local Agents/Skills and push them to the backup repository."""

    target_remote = backup_remote(remote)
    temp_root = Path(tempfile.mkdtemp(prefix="agentboard-cloud-backup-"))
    staging = temp_root / "snapshot"
    workdir = temp_root / "repo"
    staging.mkdir(parents=True, exist_ok=True)
    workdir.mkdir(parents=True, exist_ok=True)
    try:
        snapshot = _build_snapshot(settings, Path(config_dir), staging)
        _run_git(["init", "-q", "-b", "main"], workdir, timeout=timeout)
        _run_git(["remote", "add", "origin", target_remote], workdir, timeout=timeout)

        branch = "main"
        head = _run_git(
            ["ls-remote", "--symref", "origin", "HEAD"],
            workdir,
            timeout=timeout,
        )
        match = _BRANCH_RE.search(head.stdout or "")
        if match:
            branch = match.group(1)

        fetched = _run_git(
            ["fetch", "--depth", "1", "origin", branch],
            workdir,
            timeout=timeout,
            check=False,
        )
        if fetched.returncode == 0:
            _run_git(
                ["checkout", "-q", "-B", branch, "FETCH_HEAD"],
                workdir,
                timeout=timeout,
            )

        _clear_worktree(workdir)
        _copy_staging_into(staging, workdir)
        _run_git(["add", "-A"], workdir, timeout=timeout)
        status = _run_git(["status", "--porcelain"], workdir, timeout=timeout)
        changed = bool((status.stdout or "").strip())
        stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        if changed:
            _run_git(
                [
                    "-c",
                    f"user.name={GIT_USER_NAME}",
                    "-c",
                    f"user.email={GIT_USER_EMAIL}",
                    "commit",
                    "-q",
                    "-m",
                    f"chore: backup agents and skills {stamp}",
                ],
                workdir,
                timeout=timeout,
            )
        head_commit = _run_git(["rev-parse", "HEAD"], workdir, timeout=timeout).stdout.strip()
        pushed = False
        if changed or fetched.returncode != 0:
            push = _run_git(
                ["push", "origin", f"HEAD:refs/heads/{branch}"],
                workdir,
                timeout=timeout,
                check=False,
            )
            if push.returncode != 0:
                detail = (push.stderr or push.stdout or "").strip()
                if len(detail) > 600:
                    detail = detail[:600] + "..."
                raise ValueError(
                    "推送云端备份失败，请确认本机 GitHub 凭据可用且拥有该仓库写权限："
                    f"{detail or '未知错误'}"
                )
            pushed = True
        return {
            "ok": True,
            "remote": target_remote,
            "branch": branch,
            "commit": head_commit[:12],
            "changed": changed,
            "pushed": pushed,
            "counts": snapshot["counts"],
            "updatedAt": datetime.now().isoformat(timespec="seconds"),
        }
    finally:
        shutil.rmtree(temp_root, ignore_errors=True)

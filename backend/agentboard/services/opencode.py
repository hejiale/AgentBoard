"""OpenCode integration: path discovery, agent files, skills, MCP and validation."""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
import threading
import time
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

from agentboard.config import Settings
from agentboard.services.agent_profiles import (
    build_route_table,
    default_profile,
    delete_profile,
    ensure_route_fixtures,
    evaluate_route_table,
    normalize_profile,
    normalize_route_fixtures,
    permission_boundary_errors,
    profile_path,
    prompt_warnings,
    read_profile,
    read_route_fixtures,
    read_route_log_with_warning,
    route_fixtures_path,
    route_preview,
    validate_profile,
    write_profile,
    write_route_fixtures,
    write_route_table,
)
from agentboard.services.agent_skills import (
    append_skills_block,
    merge_skill_permissions,
    parse_skills_block,
    runtime_skill_id,
    skill_permission_effect,
)
from agentboard.services.backup import BackupStore
from agentboard.services.codex import (
    build_codex_agent_toml,
    codex_agent_name,
    codex_agents_dir,
    codex_skills_dir,
)
from agentboard.services.frontmatter import agent_meta, dump_agent_markdown, split_frontmatter
from agentboard.services.project_sync import (
    apply_project_sync,
)
from agentboard.services.project_sync import (
    preview_project_sync as preview_project_sync_files,
)
from agentboard.services.skills import (
    COPY_IGNORE,
    default_skill_dir,
    description_zh_of,
    read_skill_document,
    read_skill_markdown,
    remote_skill,
    validate_dir_name,
    write_skill_markdown,
)
from agentboard.services.test_steps import normalize_steps
from agentboard.services.text_clean import looks_corrupted, strip_control_chars
from agentboard.services.text_read import read_json_object

log = logging.getLogger("agentboard.opencode")

BUILTIN_AGENTS = {"build", "plan", "general", "explore", "compaction", "title", "summary"}
CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class OpenCodeNotFound(RuntimeError):
    pass


class GenerationError(ValueError):
    """AI generation failed, with the raw CLI process attached for inspection."""

    def __init__(self, message: str, log: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.log = log


def run_cli(
    args: list[str],
    cwd: Path | None = None,
    timeout: int = 60,
    on_line: Callable[[str, str], None] | None = None,
) -> subprocess.CompletedProcess[str]:
    exe = shutil.which("opencode")
    if not exe:
        raise OpenCodeNotFound("未找到 opencode CLI，请先安装 OpenCode V2")
    # NUL bytes in a prompt make Popen raise "embedded null character" before
    # the CLI even starts, so sanitise every argument here as a last line of
    # defence against corrupt agent/skill bodies coming from disk.
    cmd = [exe, *(strip_control_chars(str(arg)) for arg in args)]
    if exe.lower().endswith((".cmd", ".bat")):
        cmd = ["cmd", "/c", *cmd]
    if on_line is None:
        try:
            return subprocess.run(
                cmd,
                check=False,
                cwd=str(cwd) if cwd else None,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                creationflags=CREATE_NO_WINDOW,
            )
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError(f"opencode 执行超时（{timeout}s）") from exc

    stdout_parts: list[str] = []
    stderr_parts: list[str] = []

    proc = subprocess.Popen(
        cmd,
        cwd=str(cwd) if cwd else None,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
        creationflags=CREATE_NO_WINDOW,
    )

    def read_stream(stream: Any, parts: list[str], name: str) -> None:
        try:
            for line in iter(stream.readline, ""):
                parts.append(line)
                try:
                    on_line(name, line)
                except Exception:  # noqa: BLE001 - logging must not kill the reader
                    pass
        finally:
            stream.close()

    readers = [
        threading.Thread(
            target=read_stream,
            args=(proc.stdout, stdout_parts, "stdout"),
            daemon=True,
        ),
        threading.Thread(
            target=read_stream,
            args=(proc.stderr, stderr_parts, "stderr"),
            daemon=True,
        ),
    ]
    for reader in readers:
        reader.start()

    try:
        returncode = proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        proc.kill()
        proc.wait()
        for reader in readers:
            reader.join(timeout=2)
        raise RuntimeError(f"opencode 执行超时（{timeout}s）") from exc

    for reader in readers:
        reader.join(timeout=5)
    return subprocess.CompletedProcess(
        cmd, returncode, "".join(stdout_parts), "".join(stderr_parts)
    )


def _prepare_cli_prompt(prompt: str, limit: int = 6_000) -> str:
    """Flatten and escape a prompt for the Windows ``opencode.cmd`` shim."""

    # opencode on Windows is a .cmd wrapper: multi-line arguments get split
    # by cmd.exe, so keep the whole prompt on one line.
    text = "；".join(
        part.strip() for part in strip_control_chars(prompt).splitlines() if part.strip()
    )
    # Neutralize characters that cmd.exe would otherwise interpret.
    text = (
        text.replace('"', '“')
        .replace("&", "＆")
        .replace("|", "｜")
        .replace("<", "＜")
        .replace(">", "＞")
        .replace("^", "＾")
        .replace("%", "％")
    )
    if len(text) > limit:
        text = text[:limit] + "…"
    return text


def _generation_log(
    command: str,
    cwd: Path,
    prompt: str,
    proc: subprocess.CompletedProcess[str],
    duration_ms: int,
) -> dict[str, Any]:
    return {
        "command": command,
        "cwd": str(cwd),
        "prompt": prompt,
        "stdout": proc.stdout or "",
        "stderr": proc.stderr or "",
        "exitCode": proc.returncode,
        "durationMs": duration_ms,
    }


_CONTEXT_LIMIT_HINTS = (
    "maximum context length",
    "context length",
    "token count exceeds",
    "too many tokens",
    "context_length_exceeded",
)


def _extract_generation_error(output: str) -> str | None:
    """Pull the provider message out of opencode's JSON error event."""

    for line in output.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(event, dict):
            continue
        error = event.get("error")
        if event.get("type") != "error" and not error:
            continue
        message = ""
        if isinstance(error, dict):
            message = str(error.get("message") or "").strip()
            if not message:
                data = error.get("data")
                if isinstance(data, dict):
                    message = str(data.get("message") or "").strip()
        elif isinstance(error, str):
            message = error.strip()
        if message:
            return message
    return None


def _generation_failure_message(
    prefix: str, proc: subprocess.CompletedProcess[str]
) -> str:
    """Turn raw CLI/provider output into a short actionable message."""

    raw = "\n".join(
        part.strip() for part in (proc.stdout or "", proc.stderr or "") if part.strip()
    )
    detail = _extract_generation_error(raw)
    if not detail:
        return f"{prefix}：{raw[:500] or 'opencode run 返回非 0'}"
    if len(detail) > 360:
        detail = detail[:360] + "…"
    lowered = detail.lower()
    if any(hint in lowered for hint in _CONTEXT_LIMIT_HINTS):
        return (
            f"{prefix}：模型上下文长度不足（输入 + 输出超过上限）。"
            "请在「工作台设置 → AI 生成模型」换用上下文更大的模型，"
            f"或缩短生成内容后重试。原始错误：{detail}"
        )
    return f"{prefix}：{detail}"


def _version_of(command: str) -> str | None:
    exe = shutil.which(command)
    if not exe:
        return None
    cmd = [exe, "--version"]
    if exe.lower().endswith((".cmd", ".bat")):
        cmd = ["cmd", "/c", *cmd]
    try:
        proc = subprocess.run(
            cmd,
            check=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15,
            creationflags=CREATE_NO_WINDOW,
        )
        text = (proc.stdout or proc.stderr).strip().splitlines()
        return text[0] if text else None
    except Exception:  # noqa: BLE001 - doctor should never crash
        return None


class OpenCodeService:
    def __init__(self, settings: Settings, backups: BackupStore) -> None:
        self.settings = settings
        self.backups = backups
        self._paths: dict[str, str] | None = None
        self._paths_at = 0.0
        self._models: list[str] | None = None
        self._models_at = 0.0
        self._version: str | None = None
        self._project_state_ready = False
        self._project_state_signature: tuple[tuple[str, str], ...] | None = None
        self.generation_jobs: Any = None
        self._sync_write_lock = threading.Lock()
        self._sync_generate_lock = threading.Lock()
        self._sync_refresh_lock = threading.Lock()
        self._sync_refresh_timers: dict[str, threading.Timer] = {}

    # ----------------------------------------------------------------- paths
    def paths(self, refresh: bool = False) -> dict[str, str]:
        now = time.time()
        if not refresh and self._paths and now - self._paths_at < 120:
            return self._paths
        paths: dict[str, str] = {}
        try:
            proc = run_cli(["debug", "paths"], timeout=30)
            for line in (proc.stdout or "").splitlines():
                parts = line.split(None, 1)
                if len(parts) == 2:
                    paths[parts[0].strip()] = parts[1].strip()
        except Exception as exc:  # noqa: BLE001
            log.warning("opencode debug paths failed: %s", exc)
        if "config" not in paths:
            xdg = os.environ.get("XDG_CONFIG_HOME")
            paths["config"] = str(
                Path(xdg) / "opencode" if xdg else Path.home() / ".config" / "opencode"
            )
        self._paths = paths
        self._paths_at = now
        return paths

    def config_dir(self) -> Path:
        override = self.settings.opencode_config_override
        if override:
            return override
        return Path(self.paths()["config"])

    def handle_config_dir_change(self) -> dict[str, Any]:
        """Move the active project overlay out of the old config dir and into the new one."""
        try:
            self._remove_overlay(adopt=True)
        except Exception as exc:  # noqa: BLE001 - keep the new setting, report the failure
            return {"ok": False, "output": f"清理旧配置目录 overlay 失败：{exc}"}
        active = self.settings.active_project_id
        try:
            if active:
                return self.activate_project(active, adopt=False)
            return self.reload()
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "output": str(exc)}

    def project_scopes(self) -> list[dict[str, Any]]:
        active = self.settings.active_project_id
        projects = []
        for project in self.settings.projects:
            projects.append(
                {
                    **project,
                    "exists": Path(project["path"]).is_dir(),
                    "active": project["id"] == active,
                }
            )
        projects.sort(key=lambda item: (not item["active"], item["name"].lower()))
        return projects

    # ------------------------------------------------------- project store
    def _store_root(self, project_id: str) -> Path:
        return self.settings.home / "projects" / project_id

    def _store_agents(self, project_id: str) -> Path:
        return self._store_root(project_id) / "agents"

    def _store_skills(self, project_id: str) -> Path:
        return self._store_root(project_id) / "skills"

    def _store_commands(self, project_id: str) -> Path:
        return self._store_root(project_id) / "commands"

    def _overlay_path(self) -> Path:
        return self.settings.home / "project-overlay.json"

    def _read_overlay(self) -> dict[str, Any]:
        path = self._overlay_path()
        if not path.exists():
            return {"version": 1, "activeProjectId": "", "items": []}
        data = read_json_object(path)
        if data is None:
            log.warning("project overlay is unreadable, ignoring it: %s", path)
            return {"version": 1, "activeProjectId": "", "items": []}
        data.setdefault("version", 1)
        data.setdefault("activeProjectId", "")
        data.setdefault("items", [])
        return data

    def _write_overlay(self, data: dict[str, Any]) -> None:
        path = self._overlay_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(
            json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        for attempt in range(6):
            try:
                os.replace(tmp, path)
                return
            except PermissionError:
                if attempt == 5:
                    raise
                time.sleep(0.05 * (attempt + 1))

    @staticmethod
    def _remove_path(path: Path) -> None:
        for attempt in range(6):
            try:
                if path.is_dir():
                    shutil.rmtree(path)
                elif path.exists():
                    path.unlink()
                return
            except FileNotFoundError:
                return
            except PermissionError:
                if attempt == 5:
                    raise
                time.sleep(0.05 * (attempt + 1))

    @staticmethod
    def _remove_tree(path: Path) -> None:
        for attempt in range(6):
            try:
                shutil.rmtree(path)
                return
            except FileNotFoundError:
                return
            except PermissionError:
                if attempt == 5:
                    raise
                time.sleep(0.05 * (attempt + 1))

    def _backup_overlay_target(self, target: Path, kind: str, rel: Path) -> str:
        root = (
            self.settings.home
            / "overlay-backups"
            / f"{datetime.now():%Y%m%d-%H%M%S-%f}"
            / kind
            / rel
        )
        root.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(target), str(root))
        return str(root)

    def _overlay_managed(self) -> tuple[set[Path], set[Path]]:
        agent_targets: set[Path] = set()
        skill_targets: set[Path] = set()
        for item in self._read_overlay().get("items", []):
            target = Path(item.get("target", ""))
            try:
                resolved = target.resolve()
            except OSError:
                resolved = target
            if item.get("kind") == "agent":
                agent_targets.add(resolved)
            elif item.get("kind") == "skill":
                skill_targets.add(resolved)
        return agent_targets, skill_targets

    def _remove_overlay(self, adopt: bool = True) -> None:
        data = self._read_overlay()
        for item in data.get("items", []):
            kind = item.get("kind")
            target = Path(item.get("target", ""))
            source = Path(item.get("store", ""))
            if target.exists():
                if adopt and str(source):
                    if kind == "agent":
                        source.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(target, source)
                    elif kind == "command":
                        source.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(target, source)
                    elif kind == "skill" and target.is_dir():
                        if source.exists():
                            shutil.rmtree(source, ignore_errors=True)
                        source.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copytree(target, source)
                self._remove_path(target)
            replaced = item.get("replaced")
            if replaced and Path(replaced).exists():
                target.parent.mkdir(parents=True, exist_ok=True)
                self._remove_path(target)
                shutil.move(replaced, target)
        data["items"] = []
        data["activeProjectId"] = ""
        self._write_overlay(data)

    def _apply_overlay(self, project_id: str, adopt_old: bool = True) -> None:
        self._remove_overlay(adopt=adopt_old)
        global_agents = self.config_dir() / "agents"
        global_skills = self.config_dir() / "skills"
        global_commands = self.config_dir() / "commands"
        items: list[dict[str, Any]] = []

        store_agents = self._store_agents(project_id)
        if store_agents.is_dir():
            for source in sorted(store_agents.rglob("*.md")):
                rel = source.relative_to(store_agents)
                target = global_agents / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                replaced = (
                    self._backup_overlay_target(target, "agents", rel)
                    if target.exists()
                    else None
                )
                shutil.copy2(source, target)
                items.append(
                    {
                        "kind": "agent",
                        "id": rel.as_posix()[:-3],
                        "store": str(source),
                        "target": str(target),
                        "replaced": replaced,
                    }
                )

        store_skills = self._store_skills(project_id)
        if store_skills.is_dir():
            for skill_md in sorted(store_skills.rglob("SKILL.md")):
                source_dir = skill_md.parent
                rel = source_dir.relative_to(store_skills)
                target = global_skills / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                replaced = (
                    self._backup_overlay_target(target, "skills", rel)
                    if target.exists()
                    else None
                )
                shutil.copytree(source_dir, target)
                items.append(
                    {
                        "kind": "skill",
                        "id": rel.as_posix(),
                        "store": str(source_dir),
                        "target": str(target),
                        "replaced": replaced,
                    }
                )

        store_commands = self._store_commands(project_id)
        if store_commands.is_dir():
            for source in sorted(store_commands.rglob("*.md")):
                rel = source.relative_to(store_commands)
                target = global_commands / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                replaced = (
                    self._backup_overlay_target(target, "commands", rel)
                    if target.exists()
                    else None
                )
                shutil.copy2(source, target)
                items.append(
                    {
                        "kind": "command",
                        "id": rel.as_posix()[:-3],
                        "store": str(source),
                        "target": str(target),
                        "replaced": replaced,
                    }
                )

        self._write_overlay(
            {
                "version": 1,
                "activeProjectId": project_id,
                "updatedAt": datetime.now().isoformat(timespec="seconds"),
                "items": items,
            }
        )

    def _overlay_consistent(self, project_id: str) -> bool:
        data = self._read_overlay()
        if data.get("activeProjectId") != project_id:
            return False
        for item in data.get("items", []):
            if not Path(item.get("target", "")).exists():
                return False
        return True

    def _reconcile_overlay(self) -> None:
        active = self.settings.active_project_id
        data = self._read_overlay()
        if not active:
            if data.get("items"):
                self._remove_overlay(adopt=True)
            return
        if self._overlay_consistent(active):
            return
        has_store_items = any(
            path.is_file() for path in self._store_agents(active).rglob("*.md")
        ) or any(
            path.is_file() for path in self._store_skills(active).rglob("SKILL.md")
        ) or any(
            path.is_file() for path in self._store_commands(active).rglob("*.md")
        )
        if not has_store_items and not data.get("items"):
            self._write_overlay(
                {"version": 1, "activeProjectId": active, "items": []}
            )
            return
        try:
            self._apply_overlay(active)
            self.reload(active)
        except Exception as exc:  # noqa: BLE001
            log.warning("project overlay reconcile failed: %s", exc)

    def _store_has_entries(self, project_id: str) -> bool:
        for kind in ("agents", "skills", "commands"):
            root = self._store_root(project_id) / kind
            if root.is_dir() and any(path.is_file() for path in root.rglob("*")):
                return True
        return False

    @staticmethod
    def _new_migration_root(settings: Settings) -> Path:
        return (
            settings.home
            / "migrations"
            / f"{datetime.now():%Y%m%d-%H%M%S-%f}"
        )

    def _sync_project_files(
        self,
        project: dict[str, Any],
        *,
        overwrite: bool = True,
        prune: bool = False,
        regenerate_new: bool = True,
        backup_root: Path,
    ) -> dict[str, Any]:
        # Serialise imports with background body writes so a slow sync cannot
        # replace a directory while an AI job is refreshing the same project.
        with self._sync_write_lock:
            result = apply_project_sync(
                Path(project["path"]),
                self._store_root(project["id"]),
                backup_root,
                overwrite=overwrite,
                prune=prune,
                regenerate_new=regenerate_new,
            )
        by_kind = {"agents": 0, "skills": 0, "commands": 0}
        for change in result["changes"]:
            if change["status"] in {"new", "modified"}:
                by_kind[change["kind"]] = by_kind.get(change["kind"], 0) + 1
        repaired, corrupted = self._normalize_synced_skills(
            (result.get("preview") or {}).get("changes") or result["changes"]
        )
        pending = self._start_sync_generations(
            result.get("pendingGenerations") or [], project["id"]
        )
        return {
            **result,
            **by_kind,
            "repairedSkills": repaired,
            "corruptedSkills": corrupted,
            "pendingGenerations": pending,
            "skippedDescriptions": result.get("skippedDescriptions") or [],
        }

    def _start_sync_generations(
        self, pending: list[dict[str, Any]], project_id: str
    ) -> list[dict[str, Any]]:
        """Queue AI body regeneration for descriptions imported from a project."""

        started: list[dict[str, Any]] = []
        for item in pending:
            entry = {
                **item,
                "projectId": project_id,
                "scope": "project",
            }
            job_kind = "agent_sync" if item.get("kind") == "agents" else "skill_sync"
            if self.generation_jobs is None:
                entry["jobId"] = None
                entry["error"] = "生成任务服务未就绪，正文需要稍后手动重新生成"
            else:
                job = self.generation_jobs.start(job_kind, entry)
                entry["jobId"] = job["id"]
            started.append(
                {
                    "kind": entry.get("kind"),
                    "name": entry.get("name"),
                    "target": entry.get("target"),
                    "projectId": project_id,
                    "jobId": entry.get("jobId"),
                    **({"error": entry["error"]} if entry.get("error") else {}),
                }
            )
        return started

    def _refresh_after_sync_write(self, project_id: str) -> dict[str, Any] | None:
        """Re-apply the project overlay after a background body write."""

        result: dict[str, Any] | None = None
        with self._sync_write_lock:
            if self.settings.active_project_id == project_id:
                self._apply_overlay(project_id, adopt_old=False)
                result = self.reload(project_id)
        self._rebuild_routes_best_effort()
        return result

    def _schedule_sync_refresh(self, project_id: str) -> None:
        """Debounce overlay refresh when a batch of bodies finishes together."""

        with self._sync_refresh_lock:
            existing = self._sync_refresh_timers.pop(project_id, None)
            if existing is not None:
                existing.cancel()
            timer = threading.Timer(
                2.0, self._run_scheduled_sync_refresh, args=(project_id,)
            )
            timer.daemon = True
            self._sync_refresh_timers[project_id] = timer
            timer.start()

    def _run_scheduled_sync_refresh(self, project_id: str) -> None:
        with self._sync_refresh_lock:
            self._sync_refresh_timers.pop(project_id, None)
        try:
            self._refresh_after_sync_write(project_id)
        except Exception as exc:  # noqa: BLE001 - background refresh is best effort
            log.warning("scheduled sync refresh failed: %s", exc)

    def generate_synced_agent(
        self,
        payload: dict[str, Any],
        *,
        on_start: Callable[[str, Path, str], None] | None = None,
        on_line: Callable[[str, str], None] | None = None,
    ) -> dict[str, Any]:
        # A batch import can queue many items; run one AI process at a time so
        # they do not all compete for the local OpenCode model at once.
        with self._sync_generate_lock:
            return self._generate_synced_agent(
                payload, on_start=on_start, on_line=on_line
            )

    def _generate_synced_agent(
        self,
        payload: dict[str, Any],
        *,
        on_start: Callable[[str, Path, str], None] | None = None,
        on_line: Callable[[str, str], None] | None = None,
    ) -> dict[str, Any]:
        project_id = str(payload["projectId"])
        refs = payload.get("skills") or []
        resolved, _ = self.resolve_agent_skills(
            "project", project_id, refs, strict=False
        )
        generate_refs = [
            {
                "scope": item["scope"],
                "projectId": item.get("projectId"),
                "dir": item["dir"],
            }
            for item in resolved
        ]
        result = self.generate_agent_markdown(
            {
                "id": Path(str(payload["target"])).stem,
                "description": payload.get("description") or "",
                "scope": "project",
                "projectId": project_id,
                "mode": str((payload.get("meta") or {}).get("mode") or "primary"),
                "body": payload.get("body") or "",
                "skills": generate_refs,
            },
            on_start=on_start,
            on_line=on_line,
        )
        target = Path(str(payload["target"]))
        meta = dict(payload.get("meta") or {})
        description = str(payload.get("description") or "").strip()
        description_zh = str(payload.get("descriptionZh") or "").strip()
        if description:
            meta["description"] = description
        if description_zh:
            meta["description_zh"] = description_zh
        body = append_skills_block(str(result.get("markdown") or ""), resolved)
        agent_id = str(payload.get("name") or target.name).removesuffix(".md")
        snapshot = self.backups.snapshot(
            [target],
            "sync-generate-agent",
            f"{project_id}:{agent_id}",
        )
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            tmp = target.with_name(target.name + ".agentboard.tmp")
            tmp.write_text(
                dump_agent_markdown(meta, body), encoding="utf-8", newline="\n"
            )
            os.replace(tmp, target)
        except Exception:
            self.backups.rollback(snapshot["id"])
            raise
        self._schedule_sync_refresh(project_id)
        reload_result = None
        return {
            **result,
            "save": {
                "path": str(target),
                "backupId": snapshot["id"],
                "reload": reload_result,
            },
        }

    def generate_synced_skill(
        self,
        payload: dict[str, Any],
        *,
        on_start: Callable[[str, Path, str], None] | None = None,
        on_line: Callable[[str, str], None] | None = None,
    ) -> dict[str, Any]:
        with self._sync_generate_lock:
            return self._generate_synced_skill(
                payload, on_start=on_start, on_line=on_line
            )

    def _generate_synced_skill(
        self,
        payload: dict[str, Any],
        *,
        on_start: Callable[[str, Path, str], None] | None = None,
        on_line: Callable[[str, str], None] | None = None,
    ) -> dict[str, Any]:
        project_id = str(payload["projectId"])
        meta = dict(payload.get("meta") or {})
        description = str(payload.get("description") or "").strip()
        description_zh = str(payload.get("descriptionZh") or "").strip()
        result = self.generate_skill_markdown(
            {
                "name": str(meta.get("name") or payload.get("name") or ""),
                "description": description,
                "descriptionZh": description_zh,
                "body": payload.get("body") or "",
            },
            on_start=on_start,
            on_line=on_line,
        )
        target = Path(str(payload["target"]))
        if description:
            meta["description"] = description
        elif description_zh:
            meta["description"] = description_zh
        if description_zh:
            meta["description_zh"] = description_zh
        current_meta: dict[str, Any] = {}
        if target.is_file():
            try:
                current_meta, _ = read_skill_markdown(target)
            except OSError:
                current_meta = {}
        merged_meta = {**current_meta, **meta}
        snapshot = self.backups.snapshot(
            [target],
            "sync-generate-skill",
            f"{project_id}:{payload.get('name') or target.parent.name}",
        )
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            write_skill_markdown(
                target, merged_meta, str(result.get("markdown") or "")
            )
        except Exception:
            self.backups.rollback(snapshot["id"])
            raise
        self._schedule_sync_refresh(project_id)
        reload_result = None
        return {
            **result,
            "save": {
                "path": str(target),
                "backupId": snapshot["id"],
                "reload": reload_result,
            },
        }

    def _normalize_synced_skills(
        self, changes: list[dict[str, Any]]
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        """Re-write freshly synced skills whose copied file stream reads broken.

        A Windows file written by another process can expose an oversized
        ``:$DATA`` stream.  Copying it preserves that state, and the running
        client then reads uninitialised bytes and shows garbage.  If the
        project source still reads cleanly, rewrite the copied file from it so
        the stream is truncated and the UI shows the real body again.
        """

        repaired: list[dict[str, Any]] = []
        corrupted: list[dict[str, Any]] = []
        for change in changes:
            if change.get("kind") != "skills":
                continue
            if change.get("status") == "deleted":
                continue
            target_file = Path(change["target"]) / "SKILL.md"
            if not target_file.is_file():
                continue
            try:
                _, _, _, target_corrupted = read_skill_document(target_file)
            except OSError:
                target_corrupted = True
            if not target_corrupted:
                continue

            source = Path(change["source"]) / "SKILL.md" if change.get("source") else None
            fixed = False
            backup_id = ""
            if source is not None and source.is_file():
                try:
                    meta, body, _, source_corrupted = read_skill_document(source)
                except OSError:
                    source_corrupted = True
                if not source_corrupted and body.strip():
                    try:
                        snapshot = self.backups.snapshot(
                            [target_file],
                            "sync-repair-skill",
                            f"sync:{change.get('name')}",
                        )
                        write_skill_markdown(target_file, meta, body)
                        fixed = True
                        backup_id = str(snapshot["id"])
                    except Exception:  # noqa: BLE001 - keep syncing other skills
                        fixed = False
            entry = {
                "name": change.get("name"),
                "path": str(target_file),
                "backupId": backup_id or None,
            }
            if fixed:
                repaired.append(entry)
            else:
                corrupted.append(entry)
        return repaired, corrupted

    def preview_project_sync(self, project_id: str | None = None) -> dict[str, Any]:
        project = self.require_project(project_id)
        preview = preview_project_sync_files(
            Path(project["path"]), self._store_root(project["id"])
        )
        return {
            "project": project,
            "projectId": project["id"],
            **preview,
        }

    def sync_project(
        self,
        project_id: str | None = None,
        *,
        overwrite: bool = True,
        prune: bool = False,
    ) -> dict[str, Any]:
        project = self.require_project(project_id)
        backup_root = self._new_migration_root(self.settings) / project["id"]
        result = self._sync_project_files(
            project,
            overwrite=overwrite,
            prune=prune,
            backup_root=backup_root,
        )
        backup_id = ""
        restore_files = result.get("restoreFiles") or []
        if restore_files:
            backup = self.backups.register(
                restore_files,
                "sync-import",
                f"{project['name']} ({project['id']})",
            )
            backup_id = str(backup["id"])
        changed = any(
            result["counts"].get(key, 0) for key in ("new", "modified", "deleted")
        ) or bool(result.get("repairedSkills"))
        reload_result = None
        if project["id"] == self.settings.active_project_id and (
            changed or not self._overlay_consistent(project["id"])
        ):
            try:
                self._apply_overlay(project["id"], adopt_old=False)
                reload_result = self.reload(project["id"])
            except Exception as exc:  # noqa: BLE001
                log.warning("overlay after project sync failed: %s", exc)
                reload_result = {"ok": False, "output": str(exc)}
        self._project_state_ready = False
        return {
            "ok": True,
            "project": project,
            "projectId": project["id"],
            "backupDir": str(backup_root),
            "backupId": backup_id,
            "agents": result["agents"],
            "skills": result["skills"],
            "commands": result["commands"],
            "counts": result["counts"],
            "changes": result["changes"],
            "preview": result["preview"],
            "repairedSkills": result.get("repairedSkills") or [],
            "corruptedSkills": result.get("corruptedSkills") or [],
            "pendingGenerations": result.get("pendingGenerations") or [],
            "skippedDescriptions": result.get("skippedDescriptions") or [],
            "reload": reload_result,
        }

    def ensure_project_state(self) -> None:
        signature = tuple(
            (project["id"], project["path"]) for project in self.settings.projects
        )
        if self._project_state_ready and signature == self._project_state_signature:
            return
        self._project_state_ready = True
        self._project_state_signature = signature
        if not self.settings.projects:
            return
        for project in self.settings.projects:
            # Only adopt project files when AgentBoard has no copy yet. Once the
            # store has content it is authoritative; updates require an explicit
            # "import project config" action with a preview.
            if self._store_has_entries(project["id"]):
                continue
            try:
                self._sync_project_files(
                    project,
                    overwrite=True,
                    prune=False,
                    regenerate_new=False,
                    backup_root=self._new_migration_root(self.settings) / project["id"],
                )
            except Exception as exc:  # noqa: BLE001
                log.warning("initial project import failed for %s: %s", project["id"], exc)
        self._reconcile_overlay()

    def activate_project(self, project_id: str, adopt: bool = True) -> dict[str, Any]:
        self.require_project(project_id)
        self.ensure_project_state()
        previous = self.settings.active_project_id
        if previous == project_id:
            self._apply_overlay(project_id, adopt)
            result = self.reload(project_id)
            self._rebuild_routes_best_effort()
            return result
        self.settings.set_active_project(project_id)
        try:
            self._apply_overlay(project_id, adopt)
            result = self.reload(project_id)
        except Exception:
            try:
                if previous:
                    self.settings.set_active_project(previous)
                    self._apply_overlay(previous)
                    self.reload(previous)
                else:
                    self._remove_overlay(adopt=False)
            except Exception as exc:  # noqa: BLE001
                log.warning("project overlay rollback failed: %s", exc)
            raise
        if not result.get("ok"):
            log.warning("project switch reload failed: %s", result.get("output", ""))
        self._rebuild_routes_best_effort()
        return result

    def handle_project_removed(self, project_id: str) -> dict[str, Any] | None:
        manifest_active = self._read_overlay().get("activeProjectId")
        if manifest_active == project_id:
            self._remove_overlay(adopt=True)
            remaining = self.settings.active_project_id
            if remaining:
                try:
                    self._apply_overlay(remaining)
                    result = self.reload(remaining)
                    self._rebuild_routes_best_effort()
                    return result
                except Exception as exc:  # noqa: BLE001
                    log.warning("overlay after project removal failed: %s", exc)
                    return {"ok": False, "output": str(exc)}
            result = self.reload()
            self._rebuild_routes_best_effort()
            return result
        return None

    def sync_all_projects(
        self, *, overwrite: bool = True, prune: bool = False
    ) -> dict[str, Any]:
        backup_root = self._new_migration_root(self.settings)
        results: list[dict[str, Any]] = []
        changed_projects: set[str] = set()
        for project in self.settings.projects:
            entry: dict[str, Any] = {
                "id": project["id"],
                "name": project["name"],
                "path": project["path"],
                "agents": 0,
                "skills": 0,
                "commands": 0,
                "ok": True,
            }
            try:
                result = self._sync_project_files(
                    project,
                    overwrite=overwrite,
                    prune=prune,
                    backup_root=backup_root / project["id"],
                )
                entry.update(
                    agents=result["agents"],
                    skills=result["skills"],
                    commands=result["commands"],
                    counts=result["counts"],
                    repairedSkills=result.get("repairedSkills") or [],
                    corruptedSkills=result.get("corruptedSkills") or [],
                    pendingGenerations=[
                        {"projectId": project["id"], **item}
                        for item in result.get("pendingGenerations") or []
                    ],
                    skippedDescriptions=[
                        {"projectId": project["id"], **item}
                        for item in result.get("skippedDescriptions") or []
                    ],
                )
                restore_files = result.get("restoreFiles") or []
                if restore_files:
                    backup = self.backups.register(
                        restore_files,
                        "sync-import",
                        f"{project['name']} ({project['id']})",
                    )
                    entry["backupId"] = str(backup["id"])
                if any(
                    result["counts"].get(key, 0)
                    for key in ("new", "modified", "deleted")
                ) or result.get("repairedSkills"):
                    changed_projects.add(project["id"])
            except Exception as exc:  # noqa: BLE001
                entry["ok"] = False
                entry["error"] = str(exc)
            results.append(entry)

        active = self.settings.active_project_id
        reload_result = None
        if active:
            try:
                if active in changed_projects or not self._overlay_consistent(active):
                    self._apply_overlay(active, adopt_old=False)
                    reload_result = self.reload(active)
            except Exception as exc:  # noqa: BLE001
                log.warning("overlay after sync failed: %s", exc)
                reload_result = {"ok": False, "output": str(exc)}
        self._project_state_ready = False
        self._rebuild_routes_best_effort()

        return {
            "ok": all(item["ok"] for item in results),
            "backupDir": str(backup_root),
            "projects": results,
            "agents": sum(item["agents"] for item in results),
            "skills": sum(item["skills"] for item in results),
            "commands": sum(item["commands"] for item in results),
            "repairedSkills": [
                {"projectId": item["id"], **entry}
                for item in results
                for entry in item.get("repairedSkills") or []
            ],
            "corruptedSkills": [
                {"projectId": item["id"], **entry}
                for item in results
                for entry in item.get("corruptedSkills") or []
            ],
            "pendingGenerations": [
                {**entry, "projectId": item["id"]}
                for item in results
                for entry in item.get("pendingGenerations") or []
            ],
            "skippedDescriptions": [
                {**entry, "projectId": item["id"]}
                for item in results
                for entry in item.get("skippedDescriptions") or []
            ],
            "activeProjectId": active,
            "reload": reload_result,
        }

    def project_dir(self, project_id: str | None = None) -> Path:
        project = self.settings.project_by_id(project_id)
        if project is None:
            return Path.cwd()
        path = Path(project["path"])
        if not path.is_dir():
            raise ValueError(f"项目目录不存在：{path}")
        return path

    def require_project(self, project_id: str | None = None) -> dict[str, Any]:
        project = self.settings.project_by_id(project_id)
        if project is None:
            if project_id:
                raise ValueError(f"项目不存在：{project_id}")
            raise ValueError("未选择项目目录。请先在「项目」页添加项目。")
        path = Path(project["path"])
        if not path.is_dir():
            raise ValueError(f"项目目录不存在：{path}")
        return project

    def agent_roots(self) -> list[dict[str, Any]]:
        self.ensure_project_state()
        roots: list[dict[str, Any]] = [
            {
                "scope": "global",
                "projectId": None,
                "projectName": None,
                "base": self.config_dir() / "agents",
                "active": False,
            }
        ]
        for project in self.project_scopes():
            roots.append(
                {
                    "scope": "project",
                    "projectId": project["id"],
                    "projectName": project["name"],
                    "base": self._store_agents(project["id"]),
                    "active": project["active"],
                }
            )
        return roots

    def version(self) -> str | None:
        if self._version:
            return self._version
        try:
            proc = run_cli(["--version"], timeout=20)
            self._version = (proc.stdout or proc.stderr).strip().splitlines()[0]
        except Exception:  # noqa: BLE001
            self._version = None
        return self._version

    # ---------------------------------------------------------------- agents
    @staticmethod
    def _owned_key(scope: str, agent_id: str, project_id: str | None) -> str:
        if scope == "project" and project_id:
            return f"{project_id}:{agent_id}"
        return agent_id

    def _resolve_project_id(self, scope: str, project_id: str | None) -> str | None:
        if scope != "project":
            return None
        project = self.require_project(project_id)
        return project["id"]

    def _original_agent_target(
        self, payload: dict[str, Any], agent_id: str
    ) -> tuple[Path | None, str | None, str | None]:
        original_scope = payload.get("originalScope")
        if original_scope not in {"global", "project"}:
            return None, None, None
        original_project_id = payload.get("originalProjectId")
        if original_scope == "project":
            original_project_id = self._resolve_project_id(
                "project", original_project_id
            )
        else:
            original_project_id = None
        return (
            self._target(agent_id, original_scope, original_project_id),
            original_scope,
            original_project_id,
        )

    def agent_skill_options(
        self, scope: str, project_id: str | None = None
    ) -> list[dict[str, Any]]:
        """Return skills an agent in this scope may link.

        A project agent can use global skills and skills owned by its own
        project.  When the project overrides a global skill with the same
        runtime ID, the project copy is the only visible option.
        """

        if scope == "project":
            project_id = self._resolve_project_id(scope, project_id)
        elif scope == "global":
            project_id = None
        else:
            raise ValueError(f"未知的 Agent 作用域：{scope}")

        options: list[dict[str, Any]] = []
        for item in self.list_skills():
            if item["scope"] == "global":
                pass
            elif (
                scope == "project"
                and item["scope"] == "project"
                and item.get("projectId") == project_id
            ):
                pass
            else:
                continue
            runtime_id = item.get("runtimeId") or runtime_skill_id(item["dir"])
            options.append(
                {
                    "scope": item["scope"],
                    "projectId": item.get("projectId"),
                    "projectName": item.get("projectName"),
                    "dir": item["dir"],
                    "runtimeId": runtime_id,
                    "name": item["id"],
                    "description": item.get("description") or "",
                    "descriptionZh": item.get("descriptionZh") or "",
                    "active": bool(item.get("active")),
                    "path": item["path"],
                }
            )

        # Project skills take precedence over a same-ID global skill.
        options.sort(
            key=lambda item: (
                0 if item["scope"] == "project" else 1,
                item["runtimeId"].lower(),
                item["dir"].lower(),
            )
        )
        result: list[dict[str, Any]] = []
        seen: set[str] = set()
        for item in options:
            if item["runtimeId"] in seen:
                continue
            seen.add(item["runtimeId"])
            result.append(item)
        return result

    def resolve_agent_skills(
        self,
        scope: str,
        project_id: str | None,
        refs: list[dict[str, Any]] | None,
        *,
        strict: bool = True,
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        """Resolve stored refs to live skills and report missing ones."""

        options = self.agent_skill_options(scope, project_id)
        by_key = {
            (item["scope"], item.get("projectId"), item["dir"]): item for item in options
        }
        by_runtime = {item["runtimeId"]: item for item in options}
        resolved: list[dict[str, Any]] = []
        missing: list[dict[str, Any]] = []
        seen: set[str] = set()
        for raw in refs or []:
            ref_scope = str(raw.get("scope") or "global")
            ref_project = raw.get("projectId")
            ref_dir = str(raw.get("dir") or "")
            option = by_key.get((ref_scope, ref_project, ref_dir))
            if option is None and ref_scope == "global":
                # A project skill with the same runtime ID shadows the global
                # copy, so canonicalise the stored global ref to that skill.
                option = by_runtime.get(runtime_skill_id(ref_dir))
            if option is None:
                missing.append(
                    {"scope": ref_scope, "projectId": ref_project, "dir": ref_dir}
                )
                continue
            if option["runtimeId"] in seen:
                continue
            seen.add(option["runtimeId"])
            resolved.append(option)

        if missing and strict:
            labels = ", ".join(
                f"{item['scope']}:{item['dir']}" for item in missing
            )
            raise ValueError(f"Skill 不存在或不在当前作用域：{labels}")
        return resolved, missing

    def _read_agent_text(self, path: Path) -> str:
        """Read an agent file, dropping NULs so corrupt bytes stay out of the UI."""

        return strip_control_chars(path.read_text(encoding="utf-8", errors="replace"))

    def _agent_skill_state(self, path: Path) -> list[dict[str, Any]]:
        if not path.is_file():
            return []
        try:
            text = self._read_agent_text(path)
        except OSError:
            return []
        _, body, _ = split_frontmatter(text)
        items, _ = parse_skills_block(body)
        return items

    def _is_owned(
        self,
        owned: dict[str, list[str]],
        scope: str,
        agent_id: str,
        project_id: str | None,
    ) -> bool:
        key = self._owned_key(scope, agent_id, project_id)
        if f"{scope}:{key}" in owned.get(scope, []):
            return True
        # Backwards compatibility with the single-project manifest format.
        return scope == "project" and f"{scope}:{agent_id}" in owned.get(scope, [])

    def _target(self, agent_id: str, scope: str, project_id: str | None = None) -> Path:
        if scope == "project":
            project = self.require_project(project_id)
            base = self._store_agents(project["id"])
        elif scope == "global":
            base = self.config_dir() / "agents"
        else:
            raise ValueError(f"未知的 Agent 作用域：{scope}")
        target = (base / f"{agent_id}.md").resolve()
        if base.resolve() not in target.parents and target.parent != base.resolve():
            raise ValueError("非法的 Agent 路径")
        return target

    def list_agents(self) -> list[dict[str, Any]]:
        self.ensure_project_state()
        owned = self.backups.owned()
        overlay_agents, _ = self._overlay_managed()
        result: list[dict[str, Any]] = []
        for root in self.agent_roots():
            base: Path = root["base"]
            if not base.exists():
                continue
            scope = root["scope"]
            project_id = root["projectId"]
            for path in sorted(base.rglob("*.md")):
                if scope == "global" and path.resolve() in overlay_agents:
                    continue
                try:
                    text = self._read_agent_text(path)
                except OSError:
                    continue
                meta, body, had_frontmatter = split_frontmatter(text)
                agent_id = path.relative_to(base).as_posix()[:-3]
                stat = path.stat()
                linked_skills, _ = parse_skills_block(body)
                result.append(
                    {
                        "id": agent_id,
                        "scope": scope,
                        "projectId": project_id,
                        "projectName": root["projectName"],
                        "active": root["active"],
                        "path": str(path),
                        "description": str(meta.get("description") or ""),
                        "mode": str(meta.get("mode") or "primary"),
                        "model": meta.get("model"),
                        "color": meta.get("color"),
                        "hidden": bool(meta.get("hidden")),
                        "bodyLength": len(body.strip()),
                        "skillCount": len(linked_skills),
                        "updatedAt": datetime.fromtimestamp(stat.st_mtime).isoformat(
                            timespec="seconds"
                        ),
                        "owned": self._is_owned(owned, scope, agent_id, project_id),
                        "validFrontmatter": had_frontmatter,
                        "profile": read_profile(path),
                    }
                )
        result.sort(
            key=lambda item: (
                0 if item.get("active") else (1 if item["scope"] == "global" else 2),
                str(item.get("projectName") or "").lower(),
                item["id"],
            )
        )
        return result

    def get_agent(
        self, agent_id: str, scope: str, project_id: str | None = None
    ) -> dict[str, Any]:
        path = self._target(agent_id, scope, project_id)
        if not path.exists():
            raise ValueError(f"Agent 不存在: {scope}:{agent_id}")
        project = self.settings.project_by_id(project_id) if scope == "project" else None
        meta, body, _ = split_frontmatter(self._read_agent_text(path))
        linked_refs, clean_body = parse_skills_block(body)
        linked, missing = self.resolve_agent_skills(
            scope,
            project["id"] if project else None,
            linked_refs,
            strict=False,
        )
        return {
            "id": agent_id,
            "scope": scope,
            "projectId": project["id"] if project else None,
            "projectName": project["name"] if project else None,
            "path": str(path),
            "description": str(meta.get("description") or ""),
            "mode": str(meta.get("mode") or "primary"),
            "model": meta.get("model"),
            "color": meta.get("color"),
            "steps": meta.get("steps"),
            "hidden": bool(meta.get("hidden")),
            "permissions": meta.get("permissions") or [],
            "skills": linked,
            "missingSkills": missing,
            "profile": read_profile(path),
            "body": clean_body.strip(),
            "owned": self._is_owned(
                self.backups.owned(), scope, agent_id, project["id"] if project else None
            ),
        }

    def models(self) -> list[str]:
        now = time.time()
        if self._models is not None and now - self._models_at < 300:
            return self._models
        try:
            proc = run_cli(["models"], timeout=60)
            self._models = [
                line.strip() for line in (proc.stdout or "").splitlines() if line.strip()
            ]
        except Exception as exc:  # noqa: BLE001
            log.warning("opencode models failed: %s", exc)
            self._models = []
        self._models_at = now
        return self._models

    def _route_agent_items(
        self,
        exclude: tuple[str, str | None, str] | None = None,
    ) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        for item in self.list_agents():
            key = (item["scope"], item.get("projectId"), item["id"])
            if exclude and key == exclude:
                continue
            items.append(
                {
                    "id": item["id"],
                    "description": item["description"],
                    "scope": item["scope"],
                    "projectId": item.get("projectId"),
                    "mode": item.get("mode") or "primary",
                    "profile": item.get("profile") or default_profile(),
                }
            )
        return items

    def _available_agent_ids(self, project_id: str | None = None) -> set[str]:
        target = project_id or self.settings.active_project_id
        if not target:
            return {
                item["id"]
                for item in self.list_agents()
                if item["scope"] == "global" and item.get("mode") != "subagent"
            }
        return {
            item["id"]
            for item in self.list_agents()
            if item.get("mode") != "subagent"
            and (item["scope"] == "global" or item.get("projectId") == target)
        }

    def rebuild_agent_routes(self) -> dict[str, Any]:
        routes = build_route_table(self._route_agent_items())
        target = write_route_table(self.settings.home, routes)
        fixtures_path = ensure_route_fixtures(self.settings.home)
        return {
            "ok": True,
            "path": str(target),
            "count": len(routes),
            "fixturesPath": str(fixtures_path),
        }

    def route_fixtures(self) -> dict[str, Any]:
        fixtures, source, path = read_route_fixtures(self.settings.home)
        return {
            "fixtures": fixtures,
            "count": len(fixtures),
            "source": source,
            "path": path,
        }

    def save_route_fixtures(self, fixtures: Any) -> dict[str, Any]:
        target = write_route_fixtures(self.settings.home, fixtures)
        normalized = normalize_route_fixtures(fixtures)
        return {
            "ok": True,
            "path": str(target),
            "count": len(normalized),
            "fixtures": normalized,
        }

    def evaluate_agent_routes(
        self,
        fixtures: Any = None,
        project_id: str | None = None,
    ) -> dict[str, Any]:
        normalized = normalize_route_fixtures(fixtures)
        source = "request"
        path = str(route_fixtures_path(self.settings.home))
        if not normalized:
            normalized, source, path = read_route_fixtures(self.settings.home)
            if source == "default":
                write_route_fixtures(self.settings.home, normalized)
                source = "file"
        routes = build_route_table(self._route_agent_items())
        result = evaluate_route_table(
            normalized,
            routes,
            self._available_agent_ids(project_id),
        )
        result.update(
            {
                "fixturesSource": source,
                "fixturesPath": path,
                "routes": [item.get("agent") for item in routes],
                "generatedAt": datetime.now().isoformat(timespec="seconds"),
            }
        )
        return result

    def _rebuild_routes_best_effort(self) -> None:
        try:
            self.rebuild_agent_routes()
        except Exception as exc:  # noqa: BLE001 - route table must not block project switch
            log.warning("agent route rebuild failed: %s", exc)

    def preview_agent_route(
        self,
        text: str,
        project_id: str | None = None,
    ) -> dict[str, Any]:
        items = self._route_agent_items()
        return route_preview(text, items, self._available_agent_ids(project_id))

    def recent_agent_routes(
        self, limit: int = 50
    ) -> tuple[list[dict[str, Any]], str | None]:
        return read_route_log_with_warning(self.settings.home, limit)

    def preview_agent(self, payload: dict[str, Any]) -> dict[str, Any]:
        project_id = self._resolve_project_id(payload["scope"], payload.get("projectId"))
        target = self._target(payload["id"], payload["scope"], project_id)
        existing = target.exists()

        old_target, old_scope, old_project_id = self._original_agent_target(
            payload, payload["id"]
        )
        moving = bool(
            old_target is not None
            and old_target.exists()
            and old_target.resolve() != target.resolve()
        )

        raw_body = strip_control_chars(str(payload.get("body") or ""))
        body_items, clean_body = parse_skills_block(raw_body)
        # The file is the source of truth for what was linked before this save.
        state_path = old_target if moving and old_target else target
        old_items = self._agent_skill_state(state_path) if state_path.exists() else body_items
        selected = payload.get("skills")
        if selected is None:
            selected = body_items
        skills, _ = self.resolve_agent_skills(
            payload["scope"], project_id, selected, strict=True
        )

        profile_payload = payload.get("profile")
        if profile_payload is None:
            profile = read_profile(state_path) if state_path.exists() else default_profile()
        else:
            profile = normalize_profile(profile_payload)
        meta = agent_meta(payload)
        meta["permissions"] = merge_skill_permissions(
            meta.get("permissions") or [], old_items, skills
        )
        body = append_skills_block(clean_body, skills)
        warnings = self._warnings(
            payload,
            existing,
            permissions=meta["permissions"],
            skills=skills,
            profile=profile,
            body=clean_body,
            other_agents=self._route_agent_items(
                exclude=(payload["scope"], project_id, payload["id"])
            ),
        )
        if moving and old_scope and not self._is_owned(
            self.backups.owned(), old_scope, payload["id"], old_project_id
        ):
            warnings.append(
                "原 Agent 文件不是 AgentBoard 创建的，移动前会先备份；请确认不会丢失手写内容"
            )
        return {
            "markdown": dump_agent_markdown(meta, body),
            "path": str(target),
            "exists": existing,
            "warnings": warnings,
            "errors": permission_boundary_errors(meta["permissions"]),
            "skills": skills,
            "profile": profile,
        }

    def _warnings(
        self,
        payload: dict[str, Any],
        existing: bool,
        *,
        permissions: list[dict[str, Any]] | None = None,
        skills: list[dict[str, Any]] | None = None,
        profile: dict[str, Any] | None = None,
        body: str | None = None,
        other_agents: list[dict[str, Any]] | None = None,
    ) -> list[str]:
        warnings: list[str] = []
        agent_id = payload["id"]
        scope = payload["scope"]
        project_id = self._resolve_project_id(scope, payload.get("projectId"))
        model = payload.get("model")
        if model and self.models() and model.split("#")[0] not in self.models():
            warnings.append(f"模型 {model} 不在 opencode models 列表中，Agent 可能无法运行")
        if existing and not self._is_owned(
            self.backups.owned(), scope, agent_id, project_id
        ):
            warnings.append("目标文件不是 AgentBoard 创建的，保存前会先备份；请确认不会覆盖手写内容")
        if agent_id in BUILTIN_AGENTS:
            warnings.append(f"ID {agent_id} 与内置 Agent 同名，保存后会覆盖内置行为")
        effective_permissions = (
            permissions if permissions is not None else payload.get("permissions") or []
        )
        effects: dict[tuple[str, str], set[str]] = {}
        for rule in effective_permissions:
            action = str(rule.get("action") or "")
            resource = str(rule.get("resource") or "*")
            effect = str(rule.get("effect") or "allow")
            effects.setdefault((action, resource), set()).add(effect)
            broad = resource in {"*", "**", "/**", "**/*"}
            if effect != "allow" or not broad:
                continue
            if action == "*":
                warnings.append("存在 action=* / effect=allow 的全权限规则，等同于放开所有工具")
            elif action == "shell":
                warnings.append(
                    "存在 shell 全命令放行规则，建议改为 ask 或只允许 package.json 已有脚本"
                )
            elif action in {"edit", "write"}:
                warnings.append(
                    "存在 edit/write 全仓库放行规则，建议用 allowPaths/denyPaths 或缩小到具体目录"
                )
        for (action, resource), values in effects.items():
            if "allow" in values and "deny" in values:
                warnings.append(
                    f"权限冲突：{action} / {resource} 同时存在 allow 和 deny 规则"
                )
        for skill in skills or []:
            runtime_id = skill["runtimeId"]
            effect = skill_permission_effect(effective_permissions, runtime_id)
            if effect in {"ask", "deny"}:
                warnings.append(
                    f"Skill {runtime_id} 的最终权限是 {effect}，关联后不会自动加载"
                )
            if not skill.get("description"):
                warnings.append(
                    f"Skill {runtime_id} 没有英文 description，OpenCode 不会自动展示，"
                    "需要依赖 prompt 显式指定"
                )
        if profile is not None:
            warnings.extend(validate_profile(agent_id, profile, other_agents or []))
        if body:
            warnings.extend(prompt_warnings(body))
        if len((payload.get("body") or "").strip()) < 20:
            warnings.append("system prompt 过短，生成的 Agent 可能缺少必要约束")
        return warnings

    def save_agent(self, payload: dict[str, Any]) -> dict[str, Any]:
        self.ensure_project_state()
        agent_id = payload["id"]
        scope = payload["scope"]
        project_id = self._resolve_project_id(scope, payload.get("projectId"))
        target = self._target(agent_id, scope, project_id)
        old_target, old_scope, old_project_id = self._original_agent_target(
            payload, agent_id
        )
        moving = bool(
            old_target is not None
            and old_target.exists()
            and old_target.resolve() != target.resolve()
        )
        if scope == "global":
            overlay_agents, _ = self._overlay_managed()
            if target.resolve() in overlay_agents:
                can_take_over = (
                    moving
                    and old_scope == "project"
                    and old_project_id == self.settings.active_project_id
                )
                if not can_take_over:
                    raise ValueError(
                        "该 Agent ID 当前被活动项目的项目级备份占用，请切换项目或换一个 ID。"
                    )
        preview = self.preview_agent(payload)
        if preview.get("errors"):
            raise ValueError(
                "高风险权限规则被拦截，请先调整权限后再保存：\n"
                + "\n".join(str(item) for item in preview["errors"])
            )
        target.parent.mkdir(parents=True, exist_ok=True)

        owned_key = self._owned_key(scope, agent_id, project_id)
        project = self.settings.project_by_id(project_id) if scope == "project" else None
        label = f"{project['name']}:{agent_id}" if project else f"global:{agent_id}"
        target_profile = profile_path(target)
        old_profile = profile_path(old_target) if moving and old_target is not None else None
        snapshot_paths = [target, target_profile]
        if moving and old_target is not None:
            snapshot_paths.append(old_target)
        if old_profile is not None:
            snapshot_paths.append(old_profile)
        snapshot = self.backups.snapshot(
            snapshot_paths,
            "save-agent",
            label,
            owned_key=(scope, owned_key),
        )

        active = scope == "global" or self.settings.active_project_id == project_id
        try:
            if moving and old_target is not None:
                old_target.unlink()
                active_project = self.settings.active_project_id
                refresh_overlay = bool(
                    active_project
                    and (
                        (old_scope == "project" and old_project_id == active_project)
                        or (scope == "project" and project_id == active_project)
                    )
                )
                if refresh_overlay:
                    self.activate_project(active_project, adopt=False)

            tmp = target.with_name(target.name + ".agentboard.tmp")
            tmp.write_text(preview["markdown"], encoding="utf-8", newline="\n")
            os.replace(tmp, target)
            write_profile(target, preview.get("profile") or {})
            if old_profile is not None and old_profile != target_profile:
                old_profile.unlink(missing_ok=True)

            if scope == "project" and active:
                reload_result = self.activate_project(project_id, adopt=False)
            elif scope == "global":
                reload_result = self.reload()
            else:
                reload_result = {"ok": True, "output": "项目未激活，未同步到全局"}
            visible = self._agent_visible(agent_id, project_id) if active else True
        except Exception:
            self.backups.rollback(snapshot["id"])
            active_project = self.settings.active_project_id
            if active_project:
                try:
                    self.activate_project(active_project, adopt=False)
                except Exception:  # noqa: BLE001
                    pass
            raise

        if not visible:
            self.backups.rollback(snapshot["id"])
            active_project = self.settings.active_project_id
            if active_project:
                try:
                    self.activate_project(active_project, adopt=False)
                except Exception:  # noqa: BLE001
                    pass
            raise ValueError(
                "写入后 OpenCode 未发现该 Agent，已自动回滚。"
                f"请检查 frontmatter 与 opencode reload 输出：{reload_result.get('output', '')[:300]}"
            )

        if moving and old_scope:
            old_key = self._owned_key(old_scope, agent_id, old_project_id)
            if (old_scope, old_key) != (scope, owned_key):
                self.backups.unmark_owned(old_scope, old_key)

        warnings = list(preview["warnings"])
        try:
            route_result = self.rebuild_agent_routes()
        except Exception as exc:  # noqa: BLE001 - route rebuild should not undo the save
            route_result = {"ok": False, "path": "", "count": 0}
            warnings.append(f"路由表生成失败：{exc}")

        return {
            "ok": True,
            "agent": self.get_agent(agent_id, scope, project_id),
            "skills": preview.get("skills") or [],
            "path": str(target),
            "backupId": snapshot["id"],
            "warnings": warnings,
            "reload": reload_result,
            "routes": route_result,
            "verified": active,
        }

    def delete_agent(
        self, agent_id: str, scope: str, project_id: str | None = None
    ) -> dict[str, Any]:
        self.ensure_project_state()
        project_id = self._resolve_project_id(scope, project_id)
        target = self._target(agent_id, scope, project_id)
        profile_target = profile_path(target)
        if not target.exists() and not profile_target.exists():
            raise ValueError(f"Agent 不存在: {scope}:{agent_id}")
        if scope == "global":
            overlay_agents, _ = self._overlay_managed()
            if target.resolve() in overlay_agents:
                raise ValueError(
                    "该 Agent 当前被活动项目的项目级备份占用，请切换项目后再操作。"
                )
        owned_key = self._owned_key(scope, agent_id, project_id)
        project = self.settings.project_by_id(project_id) if scope == "project" else None
        label = f"{project['name']}:{agent_id}" if project else f"global:{agent_id}"
        snapshot = self.backups.snapshot(
            [target, profile_target], "delete-agent", label
        )
        target.unlink(missing_ok=True)
        delete_profile(target)
        self.backups.unmark_owned(scope, owned_key)
        active = scope == "global" or self.settings.active_project_id == project_id
        try:
            if scope == "project" and active:
                reload_result = self.activate_project(project_id, adopt=False)
            else:
                reload_result = self.reload(project_id)
        except Exception:
            self.backups.rollback(snapshot["id"])
            if scope == "project" and active:
                try:
                    self.activate_project(project_id, adopt=False)
                except Exception:  # noqa: BLE001
                    pass
            raise
        warnings: list[str] = []
        try:
            route_result = self.rebuild_agent_routes()
        except Exception as exc:  # noqa: BLE001 - deletion already succeeded
            route_result = {"ok": False, "path": "", "count": 0}
            warnings.append(f"路由表生成失败：{exc}")
        return {
            "ok": True,
            "backupId": snapshot["id"],
            "reload": reload_result,
            "stillVisible": self._agent_visible(agent_id, project_id) if active else False,
            "routes": route_result,
            "warnings": warnings,
        }

    def _agent_visible(self, agent_id: str, project_id: str | None = None) -> bool:
        # The first debug call after a reload can race with OpenCode's config
        # refresh, so retry with a small backoff before declaring failure.
        time.sleep(0.3)
        for attempt in range(4):
            try:
                proc = run_cli(
                    ["debug", "agents"], cwd=self.project_dir(project_id), timeout=60
                )
                text = proc.stdout or ""
                start = text.find("[")
                data = json.loads(text[start:]) if start >= 0 else []
                if any(item.get("id") == agent_id for item in data if isinstance(item, dict)):
                    return True
                if attempt == 3:
                    log.warning(
                        "agent %s not visible after save (cwd=%s): %s",
                        agent_id,
                        self.project_dir(project_id),
                        text[:500],
                    )
            except Exception as exc:  # noqa: BLE001
                log.warning("debug agents failed: %s", exc)
            if attempt < 3:
                time.sleep(0.6 * (attempt + 1))
        return False

    def reload(self, project_id: str | None = None) -> dict[str, Any]:
        try:
            proc = run_cli(["reload"], cwd=self.project_dir(project_id), timeout=45)
            output = ((proc.stdout or "") + (proc.stderr or "")).strip()
            return {"ok": proc.returncode == 0, "output": output}
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "output": str(exc)}

    def _command_target(
        self, command_id: str, scope: str, project_id: str | None = None
    ) -> Path:
        normalized = str(command_id or "").replace("\\", "/").strip().strip("/")
        if (
            not normalized
            or normalized.startswith("/")
            or re.match(r"^[A-Za-z]:", normalized)
            or any(part in {"", ".", ".."} for part in normalized.split("/"))
        ):
            raise ValueError("非法的命令 ID")
        if scope == "project":
            project = self.require_project(project_id)
            base = self._store_commands(project["id"])
        elif scope == "global":
            base = self.config_dir() / "commands"
        else:
            raise ValueError("未知的命令作用域")
        target = (base / f"{normalized}.md").resolve()
        base_resolved = base.resolve()
        if base_resolved not in target.parents and target.parent != base_resolved:
            raise ValueError("非法的命令路径")
        return target

    def command_path(
        self, command_id: str, scope: str, project_id: str | None = None
    ) -> str:
        return str(self._command_target(command_id, scope, project_id))

    def save_command_file(
        self,
        command_id: str,
        scope: str,
        project_id: str | None,
        markdown: str,
    ) -> dict[str, Any]:
        self.ensure_project_state()
        target = self._command_target(command_id, scope, project_id)
        target.parent.mkdir(parents=True, exist_ok=True)
        label = f"{scope}:{command_id}"
        snapshot = self.backups.snapshot([target], "save-command", label)
        active = scope == "global" or self.settings.active_project_id == project_id
        try:
            tmp = target.with_name(target.name + ".agentboard.tmp")
            tmp.write_text(markdown, encoding="utf-8", newline="\n")
            os.replace(tmp, target)
            if scope == "project" and active:
                reload_result = self.activate_project(project_id, adopt=False)
            else:
                reload_result = self.reload()
        except Exception:
            self.backups.rollback(snapshot["id"])
            if scope == "project" and active and project_id:
                try:
                    self.activate_project(project_id, adopt=False)
                except Exception:  # noqa: BLE001
                    pass
            raise
        return {
            "ok": True,
            "path": str(target),
            "backupId": snapshot["id"],
            "reload": reload_result,
        }

    def delete_command_file(
        self, command_id: str, scope: str, project_id: str | None = None
    ) -> dict[str, Any]:
        self.ensure_project_state()
        target = self._command_target(command_id, scope, project_id)
        if not target.exists():
            return {"ok": True, "removed": False, "path": str(target)}
        snapshot = self.backups.snapshot([target], "delete-command", f"{scope}:{command_id}")
        active = scope == "global" or self.settings.active_project_id == project_id
        try:
            target.unlink()
            if scope == "project" and active:
                reload_result = self.activate_project(project_id, adopt=False)
            else:
                reload_result = self.reload()
        except Exception:
            self.backups.rollback(snapshot["id"])
            raise
        return {
            "ok": True,
            "removed": True,
            "path": str(target),
            "backupId": snapshot["id"],
            "reload": reload_result,
        }

    # ---------------------------------------------------------------- skills
    def skill_locations(self) -> list[dict[str, Any]]:
        locations: list[dict[str, Any]] = [
            {
                "scope": "global",
                "projectId": None,
                "projectName": None,
                "path": str(self.config_dir() / "skills"),
                "active": False,
            }
        ]
        for project in self.project_scopes():
            base = self._store_skills(project["id"])
            if base.exists():
                locations.append(
                    {
                        "scope": "project",
                        "projectId": project["id"],
                        "projectName": project["name"],
                        "path": str(base),
                        "active": project["active"],
                    }
                )
        return locations

    def skill_roots(self) -> list[dict[str, Any]]:
        self.ensure_project_state()
        roots: list[dict[str, Any]] = [
            {
                "scope": "global",
                "projectId": None,
                "projectName": None,
                "base": self.config_dir() / "skills",
                "active": False,
                "origin": "opencode",
            }
        ]
        for project in self.project_scopes():
            base = self._store_skills(project["id"])
            if base.exists():
                roots.append(
                    {
                        "scope": "project",
                        "projectId": project["id"],
                        "projectName": project["name"],
                        "base": base,
                        "active": project["active"],
                        "origin": "project",
                    }
                )
        return roots

    def list_skills(self) -> list[dict[str, Any]]:
        self.ensure_project_state()
        _, overlay_skills = self._overlay_managed()
        seen: set[tuple[str, str]] = set()
        result: list[dict[str, Any]] = []
        for root in self.skill_roots():
            base: Path = root["base"]
            scope = root["scope"]
            project_id = root["projectId"]
            for path in sorted(base.rglob("SKILL.md")):
                if scope == "global":
                    parent = path.parent.resolve()
                    if any(
                        target == parent or target in parent.parents
                        for target in overlay_skills
                    ):
                        continue
                rel = path.parent.relative_to(base).as_posix()
                key = (project_id or "global", rel)
                if key in seen:
                    continue
                seen.add(key)
                try:
                    meta, _, had_frontmatter, corrupted = read_skill_document(path)
                except OSError:
                    meta, had_frontmatter, corrupted = {}, False, True
                result.append(
                    {
                        "id": str(meta.get("name") or rel),
                        "dir": rel,
                        "runtimeId": runtime_skill_id(rel),
                        "scope": scope,
                        "projectId": project_id,
                        "projectName": root["projectName"],
                        "origin": root.get("origin", "project"),
                        "active": root["active"],
                        "path": str(path),
                        "description": str(meta.get("description") or ""),
                        "descriptionZh": description_zh_of(meta),
                        "validFrontmatter": had_frontmatter,
                        "corrupted": corrupted,
                    }
                )
        result.sort(
            key=lambda item: (
                0 if item.get("active") else (1 if item["scope"] == "global" else 2),
                str(item.get("projectName") or "").lower(),
                item["id"],
            )
        )
        return result

    def _skill_base(self, scope: str, project_id: str | None = None) -> Path:
        if scope == "global":
            return self.config_dir() / "skills"
        if scope == "project":
            project = self.require_project(project_id)
            return self._store_skills(project["id"])
        raise ValueError(f"未知的 Skill 作用域：{scope}")

    def _skill_target(
        self, dir_name: str, scope: str, project_id: str | None = None
    ) -> tuple[Path, Path]:
        dir_name = validate_dir_name(dir_name)
        base = self._skill_base(scope, project_id).resolve()
        target = (base / dir_name).resolve()
        if target.parent != base:
            raise ValueError("非法的 Skill 路径")
        if scope == "global":
            _, overlay_skills = self._overlay_managed()
            if target in overlay_skills:
                raise ValueError(
                    "该 Skill 目录当前被活动项目的项目级备份占用，请切换项目或换一个目录名。"
                )
        return base, target

    def _skill_item(
        self, dir_name: str, scope: str, project_id: str | None = None
    ) -> dict[str, Any] | None:
        for item in self.list_skills():
            if (
                item["scope"] == scope
                and item["dir"] == dir_name
                and (project_id is None or item.get("projectId") == project_id)
            ):
                return item
        return None

    def get_skill(
        self, scope: str, project_id: str | None, dir_name: str
    ) -> dict[str, Any]:
        self.ensure_project_state()
        if scope == "project":
            project_id = self._resolve_project_id(scope, project_id)
        elif scope == "global":
            project_id = None
        else:
            raise ValueError(f"未知的 Skill 作用域：{scope}")
        dir_name = validate_dir_name(dir_name)
        _, target = self._skill_target(dir_name, scope, project_id)
        skill_file = target / "SKILL.md"
        if not skill_file.is_file():
            raise ValueError(f"Skill 不存在：{scope}:{dir_name}")
        meta, body, had_frontmatter, corrupted = read_skill_document(skill_file)
        return {
            "id": str(meta.get("name") or dir_name),
            "dir": dir_name,
            "scope": scope,
            "projectId": project_id,
            "path": str(skill_file),
            "description": str(meta.get("description") or ""),
            "descriptionZh": description_zh_of(meta),
            "body": body.strip(),
            "validFrontmatter": had_frontmatter,
            "corrupted": corrupted,
        }

    def update_skill(self, payload: dict[str, Any]) -> dict[str, Any]:
        self.ensure_project_state()
        scope = payload["scope"]
        project_id = (
            self._resolve_project_id(scope, payload.get("projectId"))
            if scope == "project"
            else None
        )
        dir_name = validate_dir_name(payload["dir"])
        _, target = self._skill_target(dir_name, scope, project_id)
        skill_file = target / "SKILL.md"
        if not skill_file.is_file():
            raise ValueError(f"Skill 不存在：{scope}:{dir_name}")

        meta, _ = read_skill_markdown(skill_file)
        body = str(payload.get("body") or "").strip()
        if not body:
            raise ValueError("请填写 SKILL.md 正文")
        if looks_corrupted(body):
            raise ValueError(
                "正文疑似乱码（文件读取异常）。请先点「尝试修复」重新读取，"
                "或从历史备份恢复后再保存，避免把乱码写回文件。"
            )
        name = str(payload.get("name") or dir_name).strip() or dir_name
        description = str(payload.get("description") or "").strip()
        description_zh = str(payload.get("descriptionZh") or "").strip()
        meta["name"] = name
        meta["description"] = description or description_zh or name
        if description_zh:
            meta["description_zh"] = description_zh
        else:
            meta.pop("description_zh", None)
            meta.pop("descriptionZh", None)

        label = f"{scope}:{dir_name}"
        snapshot = self.backups.snapshot([skill_file], "save-skill", label)
        try:
            write_skill_markdown(skill_file, meta, body)
        except Exception:
            self.backups.rollback(snapshot["id"])
            raise

        active = scope == "project" and self.settings.active_project_id == project_id
        try:
            if active:
                reload_result = self.activate_project(project_id, adopt=False)
            elif scope == "global":
                reload_result = self.reload()
            else:
                reload_result = {"ok": True, "output": "项目未激活，未同步到全局"}
        except Exception:
            self.backups.rollback(snapshot["id"])
            if active:
                try:
                    self.activate_project(project_id, adopt=False)
                except Exception:  # noqa: BLE001
                    pass
            raise

        item = self._skill_item(dir_name, scope, project_id)
        return {
            "ok": True,
            "skill": item,
            "scope": scope,
            "backupId": snapshot["id"],
            "reload": reload_result,
            "verified": active or scope == "global",
        }

    def _skill_repair_candidates(
        self,
        scope: str,
        project_id: str | None,
        dir_name: str,
        skill_file: Path,
    ) -> list[tuple[str, Path]]:
        """Known-good copies to repair a skill whose current file reads broken."""

        candidates: list[tuple[str, Path]] = [("current", skill_file)]
        if scope == "project":
            project = self.require_project(project_id)
            roots = (
                ("project", Path(project["path"]) / "skills"),
                ("project-opencode", Path(project["path"]) / ".opencode" / "skills"),
            )
            for label, root in roots:
                candidates.append((label, root / dir_name / "SKILL.md"))
        candidates.append(("global", self.config_dir() / "skills" / dir_name / "SKILL.md"))

        for entry in self.backups.list():
            for record in entry.get("files") or []:
                snapshot = record.get("snapshot")
                if not snapshot:
                    continue
                recorded = Path(str(record.get("path") or ""))
                try:
                    same_file = recorded.resolve() == skill_file.resolve()
                    same_dir = skill_file.parent.resolve() == recorded.resolve()
                except OSError:
                    same_file = same_dir = False
                if not (same_file or same_dir):
                    continue
                snapshot_path = Path(str(snapshot))
                candidate = (
                    snapshot_path / "SKILL.md" if snapshot_path.is_dir() else snapshot_path
                )
                candidates.append((f"backup:{entry.get('id')}", candidate))
        return candidates

    def _resolve_skill_scope(
        self, scope: str, project_id: str | None
    ) -> str | None:
        if scope == "project":
            return self._resolve_project_id(scope, project_id)
        if scope == "global":
            return None
        raise ValueError(f"未知的 Skill 作用域：{scope}")

    def _repair_skill_file(
        self, scope: str, project_id: str | None, dir_name: str
    ) -> dict[str, Any]:
        """Rewrite one skill from the first clean copy; the caller reloads once."""

        dir_name = validate_dir_name(dir_name)
        _, target = self._skill_target(dir_name, scope, project_id)
        skill_file = target / "SKILL.md"
        if not skill_file.is_file():
            raise ValueError(f"Skill 不存在：{scope}:{dir_name}")

        chosen: tuple[str, dict[str, Any], str] | None = None
        checked: list[str] = []
        for label, candidate in self._skill_repair_candidates(
            scope, project_id, dir_name, skill_file
        ):
            if not candidate.is_file():
                continue
            checked.append(label)
            try:
                meta, body, _, corrupted = read_skill_document(candidate)
            except OSError:
                continue
            if body.strip() and not corrupted:
                chosen = (label, meta, body)
                break

        if chosen is None:
            raise ValueError(
                "无法自动修复：当前文件、项目源文件和备份都没有可读的正文。"
                "请从历史备份恢复，或手动填写正文后再保存。"
            )

        source, meta, body = chosen
        label = f"{scope}:{dir_name}"
        snapshot = self.backups.snapshot([skill_file], "repair-skill", label)
        try:
            write_skill_markdown(skill_file, meta, body)
        except Exception:
            self.backups.rollback(snapshot["id"])
            raise

        return {
            "skill": self._skill_item(dir_name, scope, project_id),
            "repairedFrom": source,
            "checked": checked,
            "backupId": snapshot["id"],
            "active": scope == "project" and self.settings.active_project_id == project_id,
        }

    def _reload_for_skill(self, scope: str, project_id: str | None) -> dict[str, Any]:
        if scope == "project" and self.settings.active_project_id == project_id:
            return self.activate_project(project_id, adopt=False)
        if scope == "global":
            return self.reload()
        return {"ok": True, "output": "项目未激活，未同步到全局"}

    def repair_skill(
        self, scope: str, project_id: str | None, dir_name: str
    ) -> dict[str, Any]:
        """Rewrite a skill from the first clean copy and refresh its file stream.

        This is the recover path for the Windows stale ``:$DATA`` stream issue:
        the file on disk is valid UTF-8 but the running client reads a tail of
        uninitialised bytes.  Rewriting the file from a clean source truncates
        the stream and makes the client read the real content again.
        """

        self.ensure_project_state()
        project_id = self._resolve_skill_scope(scope, project_id)
        result = self._repair_skill_file(scope, project_id, dir_name)
        try:
            reload_result = self._reload_for_skill(scope, project_id)
        except Exception:
            self.backups.rollback(result["backupId"])
            if result["active"]:
                try:
                    self.activate_project(project_id, adopt=False)
                except Exception:  # noqa: BLE001
                    pass
            raise
        return {
            "ok": True,
            "skill": result["skill"],
            "scope": scope,
            "projectId": project_id,
            "repairedFrom": result["repairedFrom"],
            "checked": result["checked"],
            "backupId": result["backupId"],
            "reload": reload_result,
            "verified": result["active"] or scope == "global",
        }

    def repair_all_skills(
        self, scope: str | None = None, project_id: str | None = None
    ) -> dict[str, Any]:
        """Repair every skill whose current file reads broken, then reload once."""

        self.ensure_project_state()
        if project_id:
            project_id = self._resolve_project_id("project", project_id)
        targets = [
            item
            for item in self.list_skills()
            if item.get("corrupted")
            and (scope is None or item.get("scope") == scope)
            and (project_id is None or item.get("projectId") == project_id)
        ]

        repaired: list[dict[str, Any]] = []
        failed: list[dict[str, Any]] = []
        active_touched = False
        global_touched = False
        for item in targets:
            try:
                result = self._repair_skill_file(
                    item["scope"], item.get("projectId"), item["dir"]
                )
            except Exception as exc:  # noqa: BLE001 - report per-skill failures
                failed.append(
                    {
                        "dir": item["dir"],
                        "scope": item["scope"],
                        "projectId": item.get("projectId"),
                        "error": str(exc),
                    }
                )
                continue
            repaired.append(
                {
                    "dir": item["dir"],
                    "scope": item["scope"],
                    "projectId": item.get("projectId"),
                    "repairedFrom": result["repairedFrom"],
                    "backupId": result["backupId"],
                }
            )
            active_touched = active_touched or result["active"]
            global_touched = global_touched or item["scope"] == "global"

        reload_result: dict[str, Any] | None = None
        if active_touched:
            reload_result = self.activate_project(
                self.settings.active_project_id, adopt=False
            )
        elif global_touched:
            reload_result = self.reload()
        else:
            reload_result = {"ok": True, "output": "没有需要 reload 的 Skill"}

        return {
            "ok": not failed,
            "checked": len(targets),
            "repaired": repaired,
            "failed": failed,
            "reload": reload_result,
        }

    def _parse_text_output(self, output: str) -> str:
        texts: list[str] = []
        for line in output.splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            if event.get("type") != "text":
                continue
            part = event.get("part") or {}
            value = part.get("text")
            if isinstance(value, str) and value.strip():
                texts.append(value.strip())
        markdown = "\n\n".join(texts).strip()
        if markdown.startswith("```"):
            lines = markdown.splitlines()
            if lines and lines[0].startswith("```"):
                lines = lines[1:]
            if lines and lines[-1].strip() == "```":
                lines = lines[:-1]
            markdown = "\n".join(lines).strip()
        if markdown.startswith("---"):
            _, body, had_frontmatter = split_frontmatter(markdown)
            if had_frontmatter:
                markdown = body.strip()
        return strip_control_chars(markdown)

    def _generation_args(self) -> list[str]:
        """Shared ``opencode run`` args for every AI generation job."""

        args = ["run", "--format", "json", "--agent", "plan"]
        model = self.settings.generation_model
        if model:
            # Keep generation independent from the interactive default model:
            # an invalid default (or one with an oversized output budget) must
            # not break AgentBoard's AI helpers.
            args.extend(["--model", model])
        return args

    def _generation_command(self, args: list[str]) -> str:
        return " ".join(["opencode", *args])

    def generate_agent_markdown(
        self,
        payload: dict[str, Any],
        *,
        on_start: Callable[[str, Path, str], None] | None = None,
        on_line: Callable[[str, str], None] | None = None,
    ) -> dict[str, Any]:
        agent_id = str(payload.get("id") or "").strip()
        description = str(payload.get("description") or "").strip()
        if not description:
            raise ValueError("请先填写 Agent 描述，再让 AI 生成 System Prompt")

        scope = str(payload.get("scope") or "global")
        project_id = self._resolve_project_id(scope, payload.get("projectId"))
        mode = str(payload.get("mode") or "primary")
        warnings: list[str] = []
        current_body = strip_control_chars(str(payload.get("body") or "")).strip()
        if looks_corrupted(current_body):
            current_body = ""
            warnings.append(
                "当前正文疑似乱码（文件可能已损坏），生成时已忽略；请在生成后检查并重新保存"
            )
        if len(current_body) > 4_000:
            current_body = current_body[:4_000] + "…（已截断）"

        skills, _ = self.resolve_agent_skills(
            scope,
            project_id,
            payload.get("skills") or [],
            strict=True,
        )
        project = self.settings.project_by_id(project_id) if project_id else None
        scope_label = (
            "全局"
            if scope == "global"
            else f"项目级（{(project or {}).get('name') or project_id}）"
        )

        skill_lines: list[str] = []
        for skill in skills:
            runtime_id = skill["runtimeId"]
            name = str(skill.get("name") or "").strip()
            description_text = " ".join(
                str(skill.get("descriptionZh") or skill.get("description") or "").split()
            )
            if len(description_text) > 240:
                description_text = description_text[:240] + "…"
            line = f"- `{runtime_id}`"
            if name and name != runtime_id:
                line += f"（{name}）"
            if description_text:
                line += f"：{description_text}"
            skill_lines.append(line)
        skill_block = "\n".join(skill_lines) or "无（不要引用任何 Skill）"

        prompt = f"""你是 OpenCode Agent 提示词编写助手。请根据下面的需求，生成 Agent 的 system prompt（Markdown 正文）。

严格要求：
1. 只输出 Markdown 正文，不要 YAML frontmatter（不要输出 ---），不要用代码围栏包裹全文，不要解释你的过程。
2. 使用中文，结构清晰。建议包含：角色与职责、工作顺序、边界与禁止事项、输出与验证要求，可按需取舍。
3. 只允许引用下面列出的 Skill ID；需要时说明在什么场景调用哪个 Skill。不要编造未列出的 Skill、命令、路径、API 或字段。
4. 不要复制 Skill 的完整步骤；Skill 正文由 OpenCode 运行时按需加载，这里只说明何时使用。
5. 不要写 permissions、模型、颜色、可见性等配置；这些由 AgentBoard 单独生成。
6. 不要调用任何工具，不要读取文件，直接根据需求生成。
7. 如果提供了“当前正文”，在保留有效信息的基础上优化结构、去重、补全边界；如果没有，则从描述生成。
8. 不要提及 Plan 模式、工具限制或“无法写入文件”。
9. 不要单独输出“可用 Skills”清单；AgentBoard 会在保存时自动追加。

Agent ID：{agent_id or '未填写'}
作用域：{scope_label}
模式：{mode}
Agent 描述：{description}
可用 Skills：
{skill_block}
当前正文：{current_body or '无'}
"""
        prompt = _prepare_cli_prompt(prompt)
        args = self._generation_args()
        command = self._generation_command(args)
        if on_start is not None:
            on_start(command, self.settings.home, prompt)
        started = time.monotonic()
        try:
            kwargs = {"on_line": on_line} if on_line is not None else {}
            proc = run_cli(
                [*args, prompt],
                cwd=self.settings.home,
                timeout=300,
                **kwargs,
            )
        except Exception as exc:  # noqa: BLE001
            raise ValueError(f"AI 生成失败：{exc}") from exc
        duration_ms = int((time.monotonic() - started) * 1000)
        log = _generation_log(command, self.settings.home, prompt, proc, duration_ms)

        if proc.returncode != 0:
            raise GenerationError(_generation_failure_message("AI 生成失败", proc), log)
        markdown = self._parse_text_output(proc.stdout or "")
        if not markdown:
            raise GenerationError(
                "AI 没有返回可用正文，请检查「工作台设置 → AI 生成模型」是否可用后重试", log
            )
        return {
            "ok": True,
            "markdown": markdown,
            "skills": skills,
            "warnings": warnings,
            "log": log,
        }

    def generate_skill_markdown(
        self,
        payload: dict[str, Any],
        *,
        on_start: Callable[[str, Path, str], None] | None = None,
        on_line: Callable[[str, str], None] | None = None,
    ) -> dict[str, Any]:
        name = str(payload.get("name") or "").strip()
        description = str(payload.get("description") or "").strip()
        description_zh = str(payload.get("descriptionZh") or "").strip()
        warnings: list[str] = []
        current_body = strip_control_chars(str(payload.get("body") or "")).strip()
        if not description and not description_zh:
            raise ValueError("请先填写中文描述，再让 AI 生成正文")
        if looks_corrupted(current_body):
            current_body = ""
            warnings.append("当前正文疑似乱码（文件可能已损坏），生成时已忽略；请检查生成结果")
        if len(current_body) > 3_000:
            current_body = current_body[:3_000] + "…（已截断）"

        prompt = f"""你是 OpenCode Skill 编写助手。请根据下面的需求，生成一份可直接保存为 SKILL.md 的 Markdown 正文。

严格要求：
1. 只输出 Markdown 正文，不要 YAML frontmatter（不要输出 ---），不要用代码围栏包裹全文，不要解释你的过程。
2. 使用中文，结构清晰。建议包含：## When to use、## Inputs、## Steps、## Output、## Notes、## Examples，可按需取舍。
3. 步骤必须具体、可执行、可验证；不要编造不存在的命令、路径、API 或字段。不确定的地方写“按项目实际情况补充”。
4. 不要调用任何工具，不要读取文件，直接根据需求生成。
5. 如果提供了“当前正文”，在保留有效信息的基础上优化结构、去重、补全边界条件和注意事项；如果没有，则从需求生成。
6. 不要提及 Plan 模式、工具限制或“无法写入文件”，直接输出正文。

Skill 名称：{name or '未填写'}
中文描述：{description_zh or '未填写'}
英文描述：{description or '未填写'}
当前正文：{current_body or '无'}
"""
        prompt = _prepare_cli_prompt(prompt)
        args = self._generation_args()
        command = self._generation_command(args)
        if on_start is not None:
            on_start(command, self.settings.home, prompt)
        started = time.monotonic()
        try:
            kwargs = {"on_line": on_line} if on_line is not None else {}
            proc = run_cli(
                [*args, prompt],
                cwd=self.settings.home,
                timeout=300,
                **kwargs,
            )
        except Exception as exc:  # noqa: BLE001
            raise ValueError(f"AI 生成失败：{exc}") from exc
        duration_ms = int((time.monotonic() - started) * 1000)
        log = _generation_log(command, self.settings.home, prompt, proc, duration_ms)

        if proc.returncode != 0:
            raise GenerationError(_generation_failure_message("AI 生成失败", proc), log)
        markdown = self._parse_text_output(proc.stdout or "")
        if not markdown:
            raise GenerationError(
                "AI 没有返回可用正文，请检查「工作台设置 → AI 生成模型」是否可用后重试", log
            )
        return {"ok": True, "markdown": markdown, "warnings": warnings, "log": log}

    def generate_test_case_steps(
        self,
        payload: dict[str, Any],
        *,
        on_start: Callable[[str, Path, str], None] | None = None,
        on_line: Callable[[str, str], None] | None = None,
    ) -> dict[str, Any]:
        name = str(payload.get("name") or "").strip()
        url = str(payload.get("url") or "").strip()
        description = str(payload.get("description") or "").strip()
        current_steps = str(payload.get("steps") or "").strip()
        if not description:
            raise ValueError("请先填写用例执行描述，再让 AI 细化")
        if len(description) > 2_000:
            description = description[:2_000] + "…（已截断）"
        if len(current_steps) > 2_000:
            current_steps = current_steps[:2_000] + "\n# …（已截断）"

        project_id = str(payload.get("projectId") or "").strip()
        project = self.settings.project_by_id(project_id) if project_id else None
        project_label = (
            f"{project.get('name')} ({project.get('path')})"
            if project
            else (project_id or "未指定")
        )

        prompt = f"""你是 AgentBoard 测试用例步骤生成器。请把下面的自然语言测试描述细化成可直接执行的步骤 DSL。

严格要求：
1. 只输出步骤，每行一个动作。不要编号、不要代码围栏、不要解释、不要输出 Markdown。
2. 只允许这些动作：
   wait <毫秒>
   click text=<可见文本>
   click css=<选择器>
   fill css=<选择器> <值>
   press <按键>
   goto <同源地址或相对路径>
   assert text=<期望文本>
   assert no-api-error
   assert no-console-error
   screenshot
   # 注释
3. 页面入口已经由系统打开并自动登录；不要写登录步骤，不要输出账号、密码或任何凭据。
4. 优先使用 text= 可见文本；无法确定选择器时不要编造复杂选择器。
5. 不要 goto 外部域名，最多 20 步；输出尽量精简。
6. 如果提供了“当前步骤”，请在保留有效步骤的基础上补齐、去重和排序。
7. 涉及接口检查时，优先在关键操作后加 `assert no-api-error`。
8. 不要分析页面、不要读取文件、不要调用工具、不要反问；直接根据描述输出步骤。
9. 遇到“切换各个 tab”这类描述时，优先输出能确定的 tab 文本；不确定的 tab 不要编造。

用例名称：{name or '未填写'}
项目：{project_label}
页面 URL：{url or '未填写'}
执行描述：{description}
当前步骤：
{current_steps or '无'}
"""
        prompt = _prepare_cli_prompt(prompt)
        args = self._generation_args()
        command = self._generation_command(args)
        if on_start is not None:
            on_start(command, self.settings.home, prompt)
        started = time.monotonic()
        try:
            kwargs = {"on_line": on_line} if on_line is not None else {}
            proc = run_cli(
                [*args, prompt],
                cwd=self.settings.home,
                timeout=180,
                **kwargs,
            )
        except Exception as exc:  # noqa: BLE001
            raise ValueError(
                f"AI 细化失败：{exc}。可以缩短执行描述，或稍后重试。"
            ) from exc
        duration_ms = int((time.monotonic() - started) * 1000)
        log = _generation_log(command, self.settings.home, prompt, proc, duration_ms)

        if proc.returncode != 0:
            raise GenerationError(_generation_failure_message("AI 细化失败", proc), log)
        raw = self._parse_text_output(proc.stdout or "")
        steps, warnings = normalize_steps(raw, strict=True)
        if not steps:
            raise GenerationError(
                "AI 没有返回可执行步骤，请检查「工作台设置 → AI 生成模型」是否可用后重试", log
            )
        return {
            "ok": True,
            "markdown": steps,
            "warnings": warnings,
            "log": log,
        }

    def create_skill(self, payload: dict[str, Any]) -> dict[str, Any]:
        self.ensure_project_state()
        scope = payload["scope"]
        project_id = self._resolve_project_id(scope, payload.get("projectId"))
        dir_name = validate_dir_name(payload["dir"])
        base, target = self._skill_target(dir_name, scope, project_id)
        if target.exists():
            raise ValueError(f"Skill 已存在：{scope}:{dir_name}")

        name = str(payload.get("name") or dir_name).strip() or dir_name
        description = str(payload.get("description") or "").strip()
        description_zh = str(payload.get("descriptionZh") or "").strip()
        body = str(payload.get("body") or "").strip()
        if not description and not description_zh:
            raise ValueError("请至少填写一种语言的中文 / 英文描述")
        if not body:
            raise ValueError("请填写 SKILL.md 正文")

        meta: dict[str, Any] = {
            "name": name,
            "description": description or description_zh,
        }
        if description_zh:
            meta["description_zh"] = description_zh

        base.mkdir(parents=True, exist_ok=True)
        target.mkdir()
        active = scope == "global" or self.settings.active_project_id == project_id
        try:
            write_skill_markdown(target / "SKILL.md", meta, body)
            if scope == "project" and active:
                reload_result = self.activate_project(project_id, adopt=False)
            elif scope == "global":
                reload_result = self.reload()
            else:
                reload_result = {"ok": True, "output": "项目未激活，未同步到全局"}
            item = self._skill_item(dir_name, scope, project_id)
            if item is None:
                raise ValueError("写入后 OpenCode 没有发现该 Skill，已自动回滚")
        except Exception:
            shutil.rmtree(target, ignore_errors=True)
            if scope == "project" and active:
                try:
                    self.activate_project(project_id, adopt=False)
                except Exception:  # noqa: BLE001
                    pass
            raise

        warnings: list[str] = []
        if not reload_result.get("ok"):
            warnings.append("文件已写入，但 opencode reload 未成功，请手动重启 OpenCode 后确认。")
        return {
            "ok": True,
            "skill": item,
            "warnings": warnings,
            "reload": reload_result,
            "verified": active,
        }

    def import_skill(self, payload: dict[str, Any]) -> dict[str, Any]:
        self.ensure_project_state()
        scope = payload["scope"]
        project_id = self._resolve_project_id(scope, payload.get("projectId"))
        url = str(payload["url"]).strip()
        with remote_skill(url, payload.get("subpath")) as fetched:
            meta, body = read_skill_markdown(fetched.root / "SKILL.md")
            dir_name = validate_dir_name(
                payload.get("dir") or default_skill_dir(meta, fetched.root.name)
            )
            base, target = self._skill_target(dir_name, scope, project_id)
            if target.exists():
                raise ValueError(f"Skill 已存在：{scope}:{dir_name}")

            description_zh = str(
                payload.get("descriptionZh") or fetched.description_zh or ""
            ).strip()
            if description_zh and not str(meta.get("description") or "").strip():
                meta["description"] = description_zh
            if description_zh and description_zh != description_zh_of(meta):
                meta["description_zh"] = description_zh
                write_skill_markdown(fetched.root / "SKILL.md", meta, body)

            base.mkdir(parents=True, exist_ok=True)
            active = scope == "global" or self.settings.active_project_id == project_id
            try:
                shutil.copytree(fetched.root, target, ignore=COPY_IGNORE)
                if scope == "project" and active:
                    reload_result = self.activate_project(project_id, adopt=False)
                elif scope == "global":
                    reload_result = self.reload()
                else:
                    reload_result = {"ok": True, "output": "项目未激活，未同步到全局"}
                item = self._skill_item(dir_name, scope, project_id)
                if item is None:
                    raise ValueError("导入后 OpenCode 没有发现该 Skill，已自动回滚")
            except Exception:
                shutil.rmtree(target, ignore_errors=True)
                if scope == "project" and active:
                    try:
                        self.activate_project(project_id, adopt=False)
                    except Exception:  # noqa: BLE001
                        pass
                raise

            warnings = list(fetched.warnings)
            if not str(meta.get("name") or "").strip():
                warnings.append("SKILL.md 缺少 name 字段，OpenCode 可能无法识别该 Skill。")
            if not str(meta.get("description") or "").strip():
                warnings.append("SKILL.md 缺少 description 字段，OpenCode 可能无法自动选择该 Skill。")
            if not reload_result.get("ok"):
                warnings.append("文件已写入，但 opencode reload 未成功，请手动重启 OpenCode 后确认。")
            return {
                "ok": True,
                "skill": item,
                "warnings": warnings,
                "reload": reload_result,
                "source": url,
                "verified": active,
            }

    def delete_skill(
        self, scope: str, project_id: str | None, dir_name: str
    ) -> dict[str, Any]:
        self.ensure_project_state()
        if scope not in {"global", "project"}:
            raise ValueError(f"未知的 Skill 作用域：{scope}")
        if scope == "project":
            project_id = self._resolve_project_id(scope, project_id)
        else:
            project_id = None
        dir_name = validate_dir_name(dir_name)
        _, target = self._skill_target(dir_name, scope, project_id)
        if not target.is_dir():
            raise ValueError(f"Skill 不存在：{scope}:{dir_name}")

        backup = (
            self.settings.home
            / "skill-backups"
            / f"{datetime.now():%Y%m%d-%H%M%S-%f}"
            / (project_id or "global")
            / dir_name
        )
        backup.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(target, backup)
        self._remove_tree(target)

        active = scope == "project" and self.settings.active_project_id == project_id
        try:
            if active:
                reload_result = self.activate_project(project_id, adopt=False)
            elif scope == "project":
                reload_result = {"ok": True, "output": "项目未激活，未同步到全局"}
            else:
                reload_result = self.reload()
        except Exception:
            shutil.copytree(backup, target, dirs_exist_ok=True)
            if active:
                try:
                    self.activate_project(project_id, adopt=False)
                except Exception:  # noqa: BLE001
                    pass
            raise

        backup_entry = self.backups.register(
            [{"path": str(target), "existed": True, "snapshot": str(backup)}],
            "delete-skill",
            f"{scope}:{dir_name}",
        )
        return {
            "ok": True,
            "dir": dir_name,
            "scope": scope,
            "projectId": project_id,
            "backup": str(backup),
            "backupId": str(backup_entry["id"]),
            "reload": reload_result,
            "stillExists": target.exists(),
        }

    # --------------------------------------------------------- global export
    def global_targets(self) -> list[dict[str, str]]:
        """Return the global configuration roots supported by AgentBoard."""

        return [
            {
                "id": "opencode",
                "label": "OpenCode",
                "agentsDir": str(self.config_dir() / "agents"),
                "skillsDir": str(self.config_dir() / "skills"),
            },
            {
                "id": "codex",
                "label": "Codex",
                "agentsDir": str(codex_agents_dir()),
                "skillsDir": str(codex_skills_dir()),
            },
        ]

    @staticmethod
    def _normalize_global_targets(raw: Any) -> list[str]:
        values = raw if isinstance(raw, list) else [raw]
        result: list[str] = []
        for value in values:
            target = str(value or "").strip().lower()
            if target not in {"opencode", "codex"}:
                raise ValueError(f"未知的全局配置目标：{value}")
            if target not in result:
                result.append(target)
        if not result:
            raise ValueError("请至少选择一个全局配置目标")
        return result

    @staticmethod
    def _normalize_skill_relpath(value: str) -> str:
        normalized = str(value or "").replace("\\", "/").strip().strip("/")
        if not normalized or normalized.startswith("/") or re.match(r"^[A-Za-z]:", normalized):
            raise ValueError("Skill 目录必须是相对路径")
        parts = normalized.split("/")
        if any(part in {"", ".", ".."} for part in parts):
            raise ValueError("Skill 目录不合法")
        if not re.match(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,500}$", normalized):
            raise ValueError("Skill 目录包含不支持的字符")
        return "/".join(parts)

    def _skill_source_dir(
        self, scope: str, project_id: str | None, rel_path: str
    ) -> Path:
        if scope == "global":
            base = (self.config_dir() / "skills").resolve()
        elif scope == "project":
            base = self._store_skills(project_id or "").resolve()
        else:
            raise ValueError(f"未知的 Skill 作用域：{scope}")
        target = (base / rel_path).resolve()
        if target != base and base not in target.parents:
            raise ValueError("非法的 Skill 路径")
        if not (target / "SKILL.md").is_file():
            raise ValueError(f"Skill 不存在：{scope}:{rel_path}")
        return target

    def _opencode_global_skill_dir(self, rel_path: str) -> Path:
        base = (self.config_dir() / "skills").resolve()
        target = (base / rel_path).resolve()
        if target != base and base not in target.parents:
            raise ValueError("非法的 Skill 路径")
        return target

    @staticmethod
    def _append_warning(warnings: list[str], message: str) -> None:
        if message and message not in warnings:
            warnings.append(message)

    def _snapshot_export_target(
        self, target: Path, op: str, label: str
    ) -> str:
        if target.is_dir():
            backup = (
                self.settings.home
                / "export-backups"
                / f"{datetime.now():%Y%m%d-%H%M%S-%f}"
                / target.name
            )
            backup.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(target, backup)
            entry = self.backups.register(
                [{"path": str(target), "existed": True, "snapshot": str(backup)}],
                op,
                label,
            )
            return str(entry["id"])
        return str(self.backups.snapshot([target], op, label)["id"])

    @staticmethod
    def _atomic_copy_file(source: Path, target: Path) -> None:
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_name(
            f".{target.name}.agentboard-{time.time_ns()}.tmp"
        )
        try:
            shutil.copy2(source, tmp)
            os.replace(tmp, target)
        finally:
            try:
                tmp.unlink()
            except FileNotFoundError:
                pass

    @staticmethod
    def _atomic_write_text(target: Path, content: str) -> None:
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_name(
            f".{target.name}.agentboard-{time.time_ns()}.tmp"
        )
        try:
            tmp.write_text(content, encoding="utf-8", newline="\n")
            os.replace(tmp, target)
        finally:
            try:
                tmp.unlink()
            except FileNotFoundError:
                pass

    def _atomic_replace_dir(self, source: Path, target: Path) -> None:
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.parent / f".{target.name}.agentboard-{time.time_ns()}.tmp"
        try:
            shutil.copytree(source, tmp, ignore=COPY_IGNORE)
            if target.exists():
                self._remove_path(target)
            os.replace(tmp, target)
        finally:
            if tmp.exists():
                self._remove_tree(tmp)

    @staticmethod
    def _global_conflict_error(conflicts: list[tuple[str, Path]]) -> ValueError:
        lines = "\n".join(f"- {label}: {path}" for label, path in conflicts)
        return ValueError(
            "以下全局目标已存在同名文件：\n"
            f"{lines}\n"
            "如需覆盖，请勾选「覆盖已有同名文件」后重试。"
        )

    def _apply_global_export_actions(
        self,
        actions: list[dict[str, Any]],
        warnings: list[str],
        *,
        op: str,
        label: str,
    ) -> dict[str, Any]:
        backup_ids: list[str] = []
        results: list[dict[str, Any]] = []
        try:
            for action in actions:
                if action.get("status") != "write":
                    results.append(
                        {
                            "target": action["target"],
                            "ok": True,
                            "status": action.get("status", "unchanged"),
                            "path": str(action["path"]),
                            "message": action.get("message", ""),
                        }
                    )
                    continue
                target = Path(action["path"])
                backup_id = self._snapshot_export_target(target, op, label)
                backup_ids.append(backup_id)
                kind = action["kind"]
                if kind == "file-copy":
                    self._atomic_copy_file(Path(action["source"]), target)
                elif kind == "dir-copy":
                    self._atomic_replace_dir(Path(action["source"]), target)
                elif kind == "text":
                    self._atomic_write_text(target, str(action["content"]))
                else:
                    raise ValueError(f"未知的导出动作：{kind}")
                results.append(
                    {
                        "target": action["target"],
                        "ok": True,
                        "status": "written",
                        "path": str(target),
                        "backupId": backup_id,
                    }
                )

            opencode_results = [
                item
                for item in results
                if item["target"] == "opencode" and item["status"] == "written"
            ]
            if opencode_results:
                reload_result = self.reload()
                for item in opencode_results:
                    item["reload"] = reload_result
                if not reload_result.get("ok"):
                    self._append_warning(
                        warnings,
                        "OpenCode 全局文件已写入，但 opencode reload 未成功，请手动重启 OpenCode 后确认。",
                    )
        except Exception:
            for backup_id in reversed(backup_ids):
                try:
                    self.backups.rollback(backup_id)
                except Exception as exc:  # noqa: BLE001
                    log.warning("global export rollback failed (%s): %s", backup_id, exc)
            raise

        return {"ok": True, "results": results, "warnings": warnings}

    def export_agent_global(self, payload: dict[str, Any]) -> dict[str, Any]:
        self.ensure_project_state()
        agent_id = str(payload["id"])
        scope = str(payload.get("scope") or "global")
        project_id = self._resolve_project_id(scope, payload.get("projectId"))
        agent = self.get_agent(agent_id, scope, project_id)
        source = Path(agent["path"])
        targets = self._normalize_global_targets(payload.get("targets"))
        overwrite = bool(payload.get("overwrite"))

        actions: list[dict[str, Any]] = []
        warnings: list[str] = []
        conflicts: list[tuple[str, Path]] = []
        overlay_agents, _ = self._overlay_managed()
        codex_name = ""
        if "codex" in targets:
            codex_name, codex_name_changed = codex_agent_name(agent_id)
            if codex_name_changed:
                self._append_warning(
                    warnings,
                    f"Codex Agent 名称已规范化为 {codex_name}（原始 ID：{agent_id}）",
                )

        for target in targets:
            if target == "opencode":
                dest = self._target(agent_id, "global")
                if dest.resolve() in overlay_agents:
                    if (
                        scope == "project"
                        and project_id == self.settings.active_project_id
                    ):
                        actions.append(
                            {
                                "target": "opencode",
                                "path": dest,
                                "status": "already-synced",
                                "message": "当前项目副本已同步到 OpenCode 全局",
                            }
                        )
                        continue
                    raise ValueError(
                        "OpenCode 全局 Agent 当前被活动项目的项目级副本占用，"
                        "请切换项目后再导出。"
                    )
                if scope == "global":
                    actions.append(
                        {
                            "target": "opencode",
                            "path": dest,
                            "status": "already-present",
                            "message": "该 Agent 已位于 OpenCode 全局配置中",
                        }
                    )
                    continue
                if dest.resolve() == source.resolve():
                    actions.append(
                        {
                            "target": "opencode",
                            "path": dest,
                            "status": "already-present",
                            "message": "该 Agent 已位于 OpenCode 全局配置中",
                        }
                    )
                    continue
                if dest.exists() and not overwrite:
                    conflicts.append(("OpenCode Agent", dest))
                    continue
                actions.append(
                    {
                        "target": "opencode",
                        "kind": "file-copy",
                        "source": source,
                        "path": dest,
                        "status": "write",
                    }
                )
                continue

            content, codex_warnings = build_codex_agent_toml(
                agent, name=codex_name
            )
            for warning in codex_warnings:
                self._append_warning(warnings, warning)
            dest = codex_agents_dir() / f"{codex_name}.toml"
            if dest.resolve() == source.resolve():
                actions.append(
                    {
                        "target": "codex",
                        "path": dest,
                        "status": "already-present",
                        "message": "该 Agent 已位于 Codex 全局配置中",
                    }
                )
                continue
            if dest.exists() and not overwrite:
                conflicts.append(("Codex Agent", dest))
                continue
            for skill in agent.get("skills") or []:
                rel = str(skill.get("dir") or "").strip()
                if rel and not (codex_skills_dir() / rel / "SKILL.md").is_file():
                    self._append_warning(
                        warnings,
                        f"Codex 全局缺少关联 Skill「{rel}」，请单独将对应 Skill 导入 Codex。",
                    )
            actions.append(
                {
                    "target": "codex",
                    "kind": "text",
                    "content": content,
                    "path": dest,
                    "status": "write",
                }
            )

        if conflicts:
            raise self._global_conflict_error(conflicts)
        return self._apply_global_export_actions(
            actions,
            warnings,
            op="export-agent-global",
            label=f"{scope}:{agent_id}",
        )

    def export_skill_global(self, payload: dict[str, Any]) -> dict[str, Any]:
        self.ensure_project_state()
        scope = str(payload.get("scope") or "global")
        project_id = self._resolve_project_id(scope, payload.get("projectId"))
        rel_path = self._normalize_skill_relpath(str(payload["dir"]))
        source = self._skill_source_dir(scope, project_id, rel_path)
        targets = self._normalize_global_targets(payload.get("targets"))
        overwrite = bool(payload.get("overwrite"))
        meta, _, _, corrupted = read_skill_document(source / "SKILL.md")

        actions: list[dict[str, Any]] = []
        warnings: list[str] = []
        conflicts: list[tuple[str, Path]] = []
        _, overlay_skills = self._overlay_managed()
        if corrupted:
            raise ValueError("Skill 正文疑似乱码，请先修复后再导入全局配置。")
        if not str(meta.get("name") or "").strip():
            self._append_warning(warnings, "Skill 缺少 name 字段，Codex 可能无法识别。")
        if not str(meta.get("description") or "").strip():
            self._append_warning(
                warnings, "Skill 缺少 description 字段，Codex 可能无法自动选择。"
            )

        for target in targets:
            if target == "opencode":
                dest = self._opencode_global_skill_dir(rel_path)
                if dest.resolve() in overlay_skills:
                    if (
                        scope == "project"
                        and project_id == self.settings.active_project_id
                    ):
                        actions.append(
                            {
                                "target": "opencode",
                                "path": dest,
                                "status": "already-synced",
                                "message": "当前项目副本已同步到 OpenCode 全局",
                            }
                        )
                        continue
                    raise ValueError(
                        "OpenCode 全局 Skill 当前被活动项目的项目级副本占用，"
                        "请切换项目后再导出。"
                    )
                if scope == "global" or dest.resolve() == source.resolve():
                    actions.append(
                        {
                            "target": "opencode",
                            "path": dest,
                            "status": "already-present",
                            "message": "该 Skill 已位于 OpenCode 全局配置中",
                        }
                    )
                    continue
                if dest.exists() and not overwrite:
                    conflicts.append(("OpenCode Skill", dest))
                    continue
                actions.append(
                    {
                        "target": "opencode",
                        "kind": "dir-copy",
                        "source": source,
                        "path": dest,
                        "status": "write",
                    }
                )
                continue

            dest = codex_skills_dir() / rel_path
            if dest.resolve() == source.resolve():
                actions.append(
                    {
                        "target": "codex",
                        "path": dest,
                        "status": "already-present",
                        "message": "该 Skill 已位于 Codex 全局配置中",
                    }
                )
                continue
            if dest.exists() and not overwrite:
                conflicts.append(("Codex Skill", dest))
                continue
            actions.append(
                {
                    "target": "codex",
                    "kind": "dir-copy",
                    "source": source,
                    "path": dest,
                    "status": "write",
                }
            )

        if conflicts:
            raise self._global_conflict_error(conflicts)
        return self._apply_global_export_actions(
            actions,
            warnings,
            op="export-skill-global",
            label=f"{scope}:{rel_path}",
        )

    # ------------------------------------------------------------------- mcp
    def mcp_list(self) -> dict[str, Any]:
        try:
            proc = run_cli(["mcp", "list"], timeout=45)
            raw = ((proc.stdout or "") + (proc.stderr or "")).strip()
            return {"ok": proc.returncode == 0, "raw": raw}
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "raw": str(exc)}

    # ---------------------------------------------------------------- doctor
    def doctor(self) -> list[dict[str, Any]]:
        checks: list[dict[str, Any]] = []

        version = self.version()
        checks.append(
            {
                "key": "opencode",
                "label": "OpenCode CLI",
                "status": "ok" if version else "error",
                "detail": f"v{version}" if version else "未找到 opencode",
            }
        )

        config_dir = self.config_dir()
        checks.append(
            {
                "key": "config",
                "label": "全局配置目录",
                "status": "ok" if config_dir.exists() else "warn",
                "detail": str(config_dir),
            }
        )

        projects = self.settings.projects_with_status()
        active = self.settings.active_project
        if not projects:
            checks.append(
                {
                    "key": "project",
                    "label": "项目目录",
                    "status": "ok",
                    "detail": "未添加项目；项目级 Agent / Skill 不可用，不影响全局写入",
                }
            )
        else:
            missing = [item for item in projects if not item["exists"]]
            detail = f"{len(projects)} 个项目 · 当前 {active['name'] if active else '未选择'}"
            if missing:
                detail += f" · {len(missing)} 个目录不存在"
            checks.append(
                {
                    "key": "project",
                    "label": "项目目录",
                    "status": "warn" if missing else "ok",
                    "detail": detail,
                }
            )

        try:
            skills = self.list_skills()
            broken = [item for item in skills if item.get("corrupted")]
            detail = f"{len(skills)} 个 Skill"
            if broken:
                labels = "、".join(item["dir"] for item in broken[:5])
                detail += f" · {len(broken)} 个读取异常：{labels}"
            checks.append(
                {
                    "key": "skill-integrity",
                    "label": "Skill 文件读取",
                    "status": "error" if broken else "ok",
                    "detail": detail,
                }
            )
        except Exception as exc:  # noqa: BLE001 - doctor must not crash
            checks.append(
                {
                    "key": "skill-integrity",
                    "label": "Skill 文件读取",
                    "status": "warn",
                    "detail": f"检查失败：{exc}",
                }
            )

        config_file = config_dir / "opencode.jsonc"
        checks.append(
            {
                "key": "config-file",
                "label": "opencode.jsonc",
                "status": "ok" if config_file.exists() else "warn",
                "detail": str(config_file),
            }
        )

        node_version = _version_of("node")
        checks.append(
            {
                "key": "node",
                "label": "Node",
                "status": "ok" if node_version else "error",
                "detail": node_version or "未找到 node",
            }
        )
        pnpm_version = _version_of("pnpm")
        checks.append(
            {
                "key": "pnpm",
                "label": "pnpm",
                "status": "ok" if pnpm_version else "warn",
                "detail": pnpm_version or "未找到 pnpm",
            }
        )

        try:
            import playwright  # noqa: F401

            playwright_status = ("ok", "已安装 playwright")
        except Exception:  # noqa: BLE001
            playwright_status = ("warn", "未安装 playwright（浏览器自测不可用）")
        checks.append(
            {
                "key": "playwright",
                "label": "Playwright",
                "status": playwright_status[0],
                "detail": playwright_status[1],
            }
        )

        return checks

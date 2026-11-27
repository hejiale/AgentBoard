"""OpenCode integration: path discovery, agent files, skills, MCP and validation."""

from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from agentboard.config import Settings
from agentboard.services.backup import BackupStore
from agentboard.services.frontmatter import agent_meta, dump_agent_markdown, split_frontmatter
from agentboard.services.skills import (
    COPY_IGNORE,
    default_skill_dir,
    description_zh_of,
    read_skill_markdown,
    remote_skill,
    validate_dir_name,
    write_skill_markdown,
)

log = logging.getLogger("agentboard.opencode")

BUILTIN_AGENTS = {"build", "plan", "general", "explore", "compaction", "title", "summary"}
CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class OpenCodeNotFound(RuntimeError):
    pass


def run_cli(
    args: list[str], cwd: Path | None = None, timeout: int = 60
) -> subprocess.CompletedProcess[str]:
    exe = shutil.which("opencode")
    if not exe:
        raise OpenCodeNotFound("未找到 opencode CLI，请先安装 OpenCode V2")
    cmd = [exe, *args]
    if exe.lower().endswith((".cmd", ".bat")):
        cmd = ["cmd", "/c", *cmd]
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
        raise RuntimeError(f"opencode {' '.join(args)} 超时（{timeout}s）") from exc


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

    def _overlay_path(self) -> Path:
        return self.settings.home / "project-overlay.json"

    def _read_overlay(self) -> dict[str, Any]:
        path = self._overlay_path()
        if not path.exists():
            return {"version": 1, "activeProjectId": "", "items": []}
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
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
        if path.is_dir():
            shutil.rmtree(path, ignore_errors=True)
        elif path.exists():
            path.unlink()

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

    def _apply_overlay(self, project_id: str) -> None:
        self._remove_overlay(adopt=True)
        global_agents = self.config_dir() / "agents"
        global_skills = self.config_dir() / "skills"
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

    def _migrate_legacy_project(self, project: dict[str, Any], backup_root: Path) -> None:
        base = Path(project["path"])
        if not base.is_dir():
            return
        store_agents = self._store_agents(project["id"])
        store_skills = self._store_skills(project["id"])
        agent_root = base / ".opencode" / "agents"
        if agent_root.is_dir():
            for source in sorted(agent_root.rglob("*.md")):
                rel = source.relative_to(agent_root)
                backup = backup_root / "agents" / rel
                backup.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, backup)
                destination = store_agents / rel
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, destination)
                source.unlink()
                log.info("migrated project agent %s:%s", project["id"], rel.as_posix())

        for skills_root in (base / "skills", base / ".opencode" / "skills"):
            if not skills_root.is_dir():
                continue
            for skill_md in sorted(skills_root.rglob("SKILL.md")):
                source_dir = skill_md.parent
                rel = source_dir.relative_to(skills_root)
                backup = backup_root / "skills" / rel
                backup.parent.mkdir(parents=True, exist_ok=True)
                if backup.exists():
                    shutil.rmtree(backup)
                shutil.copytree(source_dir, backup)
                destination = store_skills / rel
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copytree(source_dir, destination, dirs_exist_ok=True)
                shutil.rmtree(source_dir)
                log.info("migrated project skill %s:%s", project["id"], rel.as_posix())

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
        backup_root = (
            self.settings.home
            / "migrations"
            / f"{datetime.now():%Y%m%d-%H%M%S-%f}"
        )
        for project in self.settings.projects:
            try:
                self._migrate_legacy_project(project, backup_root / project["id"])
            except Exception as exc:  # noqa: BLE001
                log.warning("migrate project %s failed: %s", project["id"], exc)
        self._reconcile_overlay()

    def activate_project(self, project_id: str) -> dict[str, Any]:
        project = self.require_project(project_id)
        self.ensure_project_state()
        previous = self.settings.active_project_id
        if previous == project_id:
            self._apply_overlay(project_id)
            return self.reload(project_id)
        self.settings.set_active_project(project_id)
        try:
            self._apply_overlay(project_id)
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
        return result

    def handle_project_removed(self, project_id: str) -> None:
        manifest_active = self._read_overlay().get("activeProjectId")
        if manifest_active == project_id:
            self._remove_overlay(adopt=True)
            remaining = self.settings.active_project_id
            if remaining:
                try:
                    self._apply_overlay(remaining)
                    self.reload(remaining)
                except Exception as exc:  # noqa: BLE001
                    log.warning("overlay after project removal failed: %s", exc)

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
                    text = path.read_text(encoding="utf-8", errors="replace")
                except OSError:
                    continue
                meta, body, had_frontmatter = split_frontmatter(text)
                agent_id = path.relative_to(base).as_posix()[:-3]
                stat = path.stat()
                owned_key = self._owned_key(scope, agent_id, project_id)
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
                        "updatedAt": datetime.fromtimestamp(stat.st_mtime).isoformat(
                            timespec="seconds"
                        ),
                        "owned": self._is_owned(owned, scope, agent_id, project_id),
                        "validFrontmatter": had_frontmatter,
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
        meta, body, _ = split_frontmatter(path.read_text(encoding="utf-8", errors="replace"))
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
            "body": body.strip(),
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

    def preview_agent(self, payload: dict[str, Any]) -> dict[str, Any]:
        project_id = self._resolve_project_id(payload["scope"], payload.get("projectId"))
        target = self._target(payload["id"], payload["scope"], project_id)
        existing = target.exists()
        warnings = self._warnings(payload, existing)
        return {
            "markdown": dump_agent_markdown(agent_meta(payload), payload.get("body") or ""),
            "path": str(target),
            "exists": existing,
            "warnings": warnings,
        }

    def _warnings(self, payload: dict[str, Any], existing: bool) -> list[str]:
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
        for rule in payload.get("permissions") or []:
            if rule.get("action") == "*" and rule.get("effect") == "allow":
                warnings.append("存在 action=* / effect=allow 的全权限规则，等同于放开所有工具")
                break
        if len((payload.get("body") or "").strip()) < 20:
            warnings.append("system prompt 过短，生成的 Agent 可能缺少必要约束")
        return warnings

    def save_agent(self, payload: dict[str, Any]) -> dict[str, Any]:
        self.ensure_project_state()
        agent_id = payload["id"]
        scope = payload["scope"]
        project_id = self._resolve_project_id(scope, payload.get("projectId"))
        target = self._target(agent_id, scope, project_id)
        if scope == "global":
            overlay_agents, _ = self._overlay_managed()
            if target.resolve() in overlay_agents:
                raise ValueError(
                    "该 Agent ID 当前被活动项目的项目级备份占用，请切换项目或换一个 ID。"
                )
        preview = self.preview_agent(payload)
        target.parent.mkdir(parents=True, exist_ok=True)

        owned_key = self._owned_key(scope, agent_id, project_id)
        project = self.settings.project_by_id(project_id) if scope == "project" else None
        label = f"{project['name']}:{agent_id}" if project else f"global:{agent_id}"
        snapshot = self.backups.snapshot(
            [target],
            "save-agent",
            label,
            owned_key=(scope, owned_key),
        )

        tmp = target.with_name(target.name + ".agentboard.tmp")
        tmp.write_text(preview["markdown"], encoding="utf-8", newline="\n")
        os.replace(tmp, target)

        active = scope == "global" or self.settings.active_project_id == project_id
        try:
            if scope == "project" and active:
                reload_result = self.activate_project(project_id)
            elif scope == "global":
                reload_result = self.reload()
            else:
                reload_result = {"ok": True, "output": "项目未激活，未同步到全局"}
            visible = self._agent_visible(agent_id, project_id) if active else True
        except Exception:
            self.backups.rollback(snapshot["id"])
            if scope == "project" and active:
                try:
                    self.activate_project(project_id)
                except Exception:  # noqa: BLE001
                    pass
            raise

        if not visible:
            self.backups.rollback(snapshot["id"])
            if scope == "project" and active:
                try:
                    self.activate_project(project_id)
                except Exception:  # noqa: BLE001
                    pass
            raise ValueError(
                "写入后 OpenCode 未发现该 Agent，已自动回滚。"
                f"请检查 frontmatter 与 opencode reload 输出：{reload_result.get('output', '')[:300]}"
            )

        return {
            "ok": True,
            "agent": self.get_agent(agent_id, scope, project_id),
            "path": str(target),
            "backupId": snapshot["id"],
            "warnings": preview["warnings"],
            "reload": reload_result,
            "verified": active,
        }

    def delete_agent(
        self, agent_id: str, scope: str, project_id: str | None = None
    ) -> dict[str, Any]:
        self.ensure_project_state()
        project_id = self._resolve_project_id(scope, project_id)
        target = self._target(agent_id, scope, project_id)
        if not target.exists():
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
        snapshot = self.backups.snapshot([target], "delete-agent", label)
        target.unlink()
        self.backups.unmark_owned(scope, owned_key)
        active = scope == "global" or self.settings.active_project_id == project_id
        try:
            if scope == "project" and active:
                reload_result = self.activate_project(project_id)
            else:
                reload_result = self.reload(project_id)
        except Exception:
            self.backups.rollback(snapshot["id"])
            if scope == "project" and active:
                try:
                    self.activate_project(project_id)
                except Exception:  # noqa: BLE001
                    pass
            raise
        return {
            "ok": True,
            "backupId": snapshot["id"],
            "reload": reload_result,
            "stillVisible": self._agent_visible(agent_id, project_id) if active else False,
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
                    meta, _ = read_skill_markdown(path)
                except OSError:
                    meta = {}
                result.append(
                    {
                        "id": str(meta.get("name") or rel),
                        "dir": rel,
                        "scope": scope,
                        "projectId": project_id,
                        "projectName": root["projectName"],
                        "active": root["active"],
                        "path": str(path),
                        "description": str(meta.get("description") or ""),
                        "descriptionZh": description_zh_of(meta),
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
                reload_result = self.activate_project(project_id)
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
                    self.activate_project(project_id)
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
                    reload_result = self.activate_project(project_id)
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
                        self.activate_project(project_id)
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
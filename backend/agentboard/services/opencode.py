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
                    "base": Path(project["path"]) / ".opencode" / "agents",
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
            base = Path(project["path"]) / ".opencode" / "agents"
        elif scope == "global":
            base = self.config_dir() / "agents"
        else:
            raise ValueError(f"未知的 Agent 作用域：{scope}")
        target = (base / f"{agent_id}.md").resolve()
        if base.resolve() not in target.parents and target.parent != base.resolve():
            raise ValueError("非法的 Agent 路径")
        return target

    def list_agents(self) -> list[dict[str, Any]]:
        owned = self.backups.owned()
        result: list[dict[str, Any]] = []
        for root in self.agent_roots():
            base: Path = root["base"]
            if not base.exists():
                continue
            scope = root["scope"]
            project_id = root["projectId"]
            for path in sorted(base.rglob("*.md")):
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
        agent_id = payload["id"]
        scope = payload["scope"]
        project_id = self._resolve_project_id(scope, payload.get("projectId"))
        target = self._target(agent_id, scope, project_id)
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

        reload_result = self.reload(project_id)
        visible = self._agent_visible(agent_id, project_id)
        if not visible:
            self.backups.rollback(snapshot["id"])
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
            "verified": True,
        }

    def delete_agent(
        self, agent_id: str, scope: str, project_id: str | None = None
    ) -> dict[str, Any]:
        project_id = self._resolve_project_id(scope, project_id)
        target = self._target(agent_id, scope, project_id)
        if not target.exists():
            raise ValueError(f"Agent 不存在: {scope}:{agent_id}")
        owned_key = self._owned_key(scope, agent_id, project_id)
        project = self.settings.project_by_id(project_id) if scope == "project" else None
        label = f"{project['name']}:{agent_id}" if project else f"global:{agent_id}"
        snapshot = self.backups.snapshot([target], "delete-agent", label)
        target.unlink()
        self.backups.unmark_owned(scope, owned_key)
        reload_result = self.reload(project_id)
        return {
            "ok": True,
            "backupId": snapshot["id"],
            "reload": reload_result,
            "stillVisible": self._agent_visible(agent_id, project_id),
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
    @staticmethod
    def _project_skill_dirs(project: dict[str, Any]) -> tuple[Path, Path]:
        base = Path(project["path"])
        return base / "skills", base / ".opencode" / "skills"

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
            preferred, fallback = self._project_skill_dirs(project)
            for base in (preferred, fallback):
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
            # ``skills/`` is used by bw-web's opencode.json;
            # ``.opencode/skills`` is the OpenCode convention.
            preferred, fallback = self._project_skill_dirs(project)
            for base in (preferred, fallback):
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
        seen: set[tuple[str, str]] = set()
        result: list[dict[str, Any]] = []
        for root in self.skill_roots():
            base: Path = root["base"]
            scope = root["scope"]
            project_id = root["projectId"]
            for path in sorted(base.rglob("SKILL.md")):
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
            preferred, fallback = self._project_skill_dirs(project)
            return preferred if preferred.exists() else fallback
        raise ValueError(f"未知的 Skill 作用域：{scope}")

    def _skill_target(
        self, dir_name: str, scope: str, project_id: str | None = None
    ) -> tuple[Path, Path]:
        dir_name = validate_dir_name(dir_name)
        base = self._skill_base(scope, project_id).resolve()
        target = (base / dir_name).resolve()
        if target.parent != base:
            raise ValueError("非法的 Skill 路径")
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
        try:
            write_skill_markdown(target / "SKILL.md", meta, body)
            reload_result = self.reload(project_id)
            item = self._skill_item(dir_name, scope, project_id)
            if item is None:
                raise ValueError("写入后 OpenCode 没有发现该 Skill，已自动回滚")
        except Exception:
            shutil.rmtree(target, ignore_errors=True)
            raise

        warnings: list[str] = []
        if not reload_result.get("ok"):
            warnings.append("文件已写入，但 opencode reload 未成功，请手动重启 OpenCode 后确认。")
        return {
            "ok": True,
            "skill": item,
            "warnings": warnings,
            "reload": reload_result,
        }

    def import_skill(self, payload: dict[str, Any]) -> dict[str, Any]:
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
            try:
                shutil.copytree(fetched.root, target, ignore=COPY_IGNORE)
                reload_result = self.reload(project_id)
                item = self._skill_item(dir_name, scope, project_id)
                if item is None:
                    raise ValueError("导入后 OpenCode 没有发现该 Skill，已自动回滚")
            except Exception:
                shutil.rmtree(target, ignore_errors=True)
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
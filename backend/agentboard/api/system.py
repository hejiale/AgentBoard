"""System / OpenCode endpoints."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask

from agentboard import __version__ as APP_VERSION
from agentboard.api.deps import get_generation_jobs, get_opencode, get_settings
from agentboard.config import DEFAULT_PORT, Settings, write_launcher_home
from agentboard.schemas import (
    SettingsPayload,
    SkillGeneratePayload,
    SkillGlobalExportPayload,
    SkillImportPayload,
    SkillPayload,
    SkillRepairAllPayload,
    SkillRepairPayload,
    SkillUpdatePayload,
)
from agentboard.services.browser import BrowserError, resolve_executable
from agentboard.services.cloud_backup import push_agents_skills_backup
from agentboard.services.export_data import create_backup_zip
from agentboard.services.generation_jobs import GenerationJobStore
from agentboard.services.opencode import OpenCodeService

router = APIRouter(tags=["system"])


@router.get("/session")
def session(
    request: Request,
    settings: Settings = Depends(get_settings),
    opencode: OpenCodeService = Depends(get_opencode),
) -> dict[str, Any]:
    active = settings.active_project
    return {
        "token": settings.token,
        "version": opencode.version(),
        "appVersion": APP_VERSION,
        "backendPort": request.url.port or int(os.environ.get("AGENTBOARD_PORT", DEFAULT_PORT)),
        "dataDir": str(settings.home),
        "referenceRoot": str(settings.reference_root) if settings.reference_root else "",
        "projectRoot": str(settings.reference_root) if settings.reference_root else "",
        "activeProjectId": settings.active_project_id,
        "activeProjectPath": active["path"] if active else "",
        "projects": settings.projects_with_status(),
        "configDir": str(opencode.config_dir()),
        "globalTargets": opencode.global_targets(),
        "browserPort": settings.browser_port,
    }


@router.get("/export")
def export_data(
    settings: Settings = Depends(get_settings),
    opencode: OpenCodeService = Depends(get_opencode),
) -> FileResponse:
    archive, temp_root = create_backup_zip(settings, opencode.config_dir())
    return FileResponse(
        path=archive,
        filename=archive.name,
        media_type="application/zip",
        background=BackgroundTask(shutil.rmtree, temp_root, ignore_errors=True),
    )


@router.post("/cloud-backup")
def cloud_backup(
    settings: Settings = Depends(get_settings),
    opencode: OpenCodeService = Depends(get_opencode),
) -> dict[str, Any]:
    return push_agents_skills_backup(settings, opencode.config_dir())


@router.get("/doctor")
def doctor(
    settings: Settings = Depends(get_settings), opencode: OpenCodeService = Depends(get_opencode)
) -> dict[str, Any]:
    checks = opencode.doctor()
    try:
        executable = resolve_executable()
        checks.append(
            {
                "key": "browser",
                "label": "Microsoft Edge",
                "status": "ok",
                "detail": str(executable),
            }
        )
    except BrowserError as exc:
        checks.append(
            {"key": "browser", "label": "Microsoft Edge", "status": "error", "detail": str(exc)}
        )
    warnings = sum(1 for item in checks if item["status"] == "warn")
    errors = sum(1 for item in checks if item["status"] == "error")
    return {"checks": checks, "warnings": warnings, "errors": errors}


@router.get("/settings")
def read_settings(
    settings: Settings = Depends(get_settings), opencode: OpenCodeService = Depends(get_opencode)
) -> dict[str, Any]:
    return {
        "settings": settings.data,
        "dataDir": str(settings.home),
        "homeSource": settings.home_source,
        "launcherPath": str(settings.launcher_path),
        "envHome": os.environ.get("AGENTBOARD_HOME", ""),
        "discovered": {
            "configDir": str(opencode.config_dir()),
            "referenceExists": bool(
                settings.reference_root and settings.reference_root.exists()
            ),
        },
    }


@router.put("/settings")
def write_settings(
    payload: SettingsPayload,
    settings: Settings = Depends(get_settings),
    opencode: OpenCodeService = Depends(get_opencode),
) -> dict[str, Any]:
    patch: dict[str, Any] = {}
    warnings: list[str] = []
    restart_required = False
    previous_config_dir = (
        opencode.config_dir() if payload.opencodeConfigDir is not None else None
    )
    if payload.dataDir is not None:
        raw_data_dir = payload.dataDir.strip()
        if raw_data_dir:
            target = Path(raw_data_dir).expanduser().resolve()
            try:
                target.mkdir(parents=True, exist_ok=True)
                probe = target / ".agentboard-write-test"
                probe.write_text("ok", encoding="utf-8")
                probe.unlink()
            except OSError as exc:
                raise ValueError(f"数据目录不可写：{target}（{exc}）") from exc
            if target != settings.home:
                if os.environ.get("AGENTBOARD_HOME", "").strip():
                    warnings.append(
                        "当前进程设置了 AGENTBOARD_HOME，环境变量优先；"
                        "请先移除该变量，重启后数据目录设置才会生效。"
                    )
                write_launcher_home(target)
                restart_required = True
    if payload.projectRoot is not None:
        raw = payload.projectRoot.strip()
        if raw:
            path = Path(raw).expanduser()
            if not path.is_dir():
                raise ValueError(f"项目目录不存在: {path}")
            resolved = str(path.resolve())
            existing = next(
                (item for item in settings.projects if item["path"] == resolved), None
            )
            if existing:
                settings.set_active_project(existing["id"])
            else:
                project = settings.add_project(resolved)
                settings.set_active_project(project["id"])
    if payload.opencodeConfigDir is not None:
        path = Path(payload.opencodeConfigDir).expanduser()
        if payload.opencodeConfigDir and not path.is_dir():
            raise ValueError(f"OpenCode 配置目录不存在: {path}")
        patch["opencodeConfigDir"] = str(path.resolve()) if payload.opencodeConfigDir else ""
    if payload.generationModel is not None:
        patch["generationModel"] = payload.generationModel

    browser_patch: dict[str, Any] = {}
    if payload.browserPort is not None:
        browser_patch["port"] = payload.browserPort
    if payload.viewportWidth or payload.viewportHeight:
        current = dict(settings.browser.get("viewport") or {})
        current["width"] = payload.viewportWidth or current.get("width") or 1280
        current["height"] = payload.viewportHeight or current.get("height") or 800
        browser_patch["viewport"] = current
    if browser_patch:
        patch["browser"] = browser_patch

    if patch:
        settings.update(patch)
        opencode.paths(refresh=True)
        if payload.opencodeConfigDir is not None:
            try:
                new_config_dir = opencode.config_dir()
            except Exception:  # noqa: BLE001
                new_config_dir = previous_config_dir
            if new_config_dir != previous_config_dir:
                result = opencode.handle_config_dir_change()
                if not result.get("ok"):
                    warnings.append(
                        "OpenCode 配置目录已保存，但 overlay 迁移或 reload 未成功："
                        f"{result.get('output') or '未知原因'}"
                    )
    return {
        "ok": True,
        "settings": settings.data,
        "warnings": warnings,
        "restartRequired": restart_required,
    }


@router.post("/reload")
def reload_config(opencode: OpenCodeService = Depends(get_opencode)) -> dict[str, Any]:
    return opencode.reload()


LOG_FILES = {
    "agentboard": "agentboard.log",
    "api-doctor": "opencode-api-doctor.log",
    "agent-router": "agent-router.log",
}


@router.get("/logs")
def read_logs(
    name: str = Query(default="agentboard"),
    lines: int = Query(default=300, ge=20, le=2000),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    filename = LOG_FILES.get(name)
    if filename is None:
        raise ValueError(f"未知日志：{name}")
    path = settings.logs_dir / filename
    if not path.is_file():
        return {
            "name": name,
            "path": str(path),
            "exists": False,
            "text": "",
            "size": 0,
            "modifiedAt": None,
        }
    try:
        content = path.read_text(encoding="utf-8", errors="replace")
        stat = path.stat()
    except OSError as exc:
        raise ValueError(f"读取日志失败：{exc}") from exc
    return {
        "name": name,
        "path": str(path),
        "exists": True,
        "text": "\n".join(content.splitlines()[-lines:]),
        "size": stat.st_size,
        "modifiedAt": datetime.fromtimestamp(stat.st_mtime).isoformat(timespec="seconds"),
    }


def _reveal_path(path: Path) -> None:
    try:
        if sys.platform == "win32":
            os.startfile(str(path))  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(path)])
        else:
            subprocess.Popen(["xdg-open", str(path)])
    except Exception as exc:  # surfaced as a 400 to the UI
        raise ValueError(f"无法打开目录：{exc}") from exc


@router.post("/reveal/{kind}")
def reveal(
    kind: str,
    settings: Settings = Depends(get_settings),
    opencode: OpenCodeService = Depends(get_opencode),
) -> dict[str, Any]:
    targets = {
        "data": settings.home,
        "logs": settings.logs_dir,
        "tests": settings.tests_dir,
        "shots": settings.shots_dir,
        "browser-profile": settings.profile_dir,
        "opencode": Path(opencode.config_dir()),
    }
    path = targets.get(kind)
    if path is None:
        raise ValueError(f"未知目录：{kind}")
    if not path.exists():
        raise ValueError(f"目录不存在：{path}")
    _reveal_path(path)
    return {"ok": True, "path": str(path)}


@router.get("/models")
def models(opencode: OpenCodeService = Depends(get_opencode)) -> dict[str, Any]:
    items = opencode.models()
    return {"models": items, "count": len(items)}


@router.get("/skills")
def skills(
    projectId: str | None = None,
    opencode: OpenCodeService = Depends(get_opencode),
) -> dict[str, Any]:
    items = opencode.list_skills()
    if projectId:
        items = [item for item in items if item.get("projectId") == projectId]
    return {
        "skills": items,
        "count": len(items),
        "projects": opencode.project_scopes(),
        "directories": opencode.skill_locations(),
    }


@router.post("/skills")
def create_skill(
    payload: SkillPayload, opencode: OpenCodeService = Depends(get_opencode)
) -> dict[str, Any]:
    return opencode.create_skill(payload.model_dump())


@router.post("/skills/generate")
def generate_skill(
    payload: SkillGeneratePayload, opencode: OpenCodeService = Depends(get_opencode)
) -> dict[str, Any]:
    return opencode.generate_skill_markdown(payload.model_dump())


@router.post("/skills/generate/jobs")
def start_skill_generation(
    payload: SkillGeneratePayload,
    jobs: GenerationJobStore = Depends(get_generation_jobs),
) -> dict[str, Any]:
    return jobs.start("skill", payload.model_dump())


@router.get("/skills/generate/jobs/{job_id}")
def get_skill_generation(
    job_id: str, jobs: GenerationJobStore = Depends(get_generation_jobs)
) -> dict[str, Any]:
    job = jobs.get(job_id)
    if job is None:
        raise ValueError("生成任务不存在或已过期")
    return job


@router.get("/skills/detail")
def get_skill(
    scope: str = Query(default="global"),
    projectId: str | None = Query(default=None),
    dir: str = Query(min_length=1),
    opencode: OpenCodeService = Depends(get_opencode),
) -> dict[str, Any]:
    return opencode.get_skill(scope, projectId, dir)


@router.put("/skills")
def update_skill(
    payload: SkillUpdatePayload, opencode: OpenCodeService = Depends(get_opencode)
) -> dict[str, Any]:
    return opencode.update_skill(payload.model_dump())


@router.post("/skills/repair")
def repair_skill(
    payload: SkillRepairPayload, opencode: OpenCodeService = Depends(get_opencode)
) -> dict[str, Any]:
    return opencode.repair_skill(
        payload.scope, payload.projectId, payload.dir
    )


@router.post("/skills/repair-all")
def repair_all_skills(
    payload: SkillRepairAllPayload,
    opencode: OpenCodeService = Depends(get_opencode),
) -> dict[str, Any]:
    return opencode.repair_all_skills(payload.scope, payload.projectId)


@router.delete("/skills")
def delete_skill(
    scope: str = Query(default="project"),
    projectId: str | None = Query(default=None),
    dir: str = Query(min_length=1),
    opencode: OpenCodeService = Depends(get_opencode),
) -> dict[str, Any]:
    return opencode.delete_skill(scope, projectId, dir)


@router.post("/skills/import")
def import_skill(
    payload: SkillImportPayload, opencode: OpenCodeService = Depends(get_opencode)
) -> dict[str, Any]:
    return opencode.import_skill(payload.model_dump())


@router.post("/skills/global-export")
def export_skill_global(
    payload: SkillGlobalExportPayload,
    opencode: OpenCodeService = Depends(get_opencode),
) -> dict[str, Any]:
    return opencode.export_skill_global(payload.model_dump())


@router.get("/mcp")
def mcp(opencode: OpenCodeService = Depends(get_opencode)) -> dict[str, Any]:
    return opencode.mcp_list()


@router.get("/paths")
def paths(opencode: OpenCodeService = Depends(get_opencode)) -> dict[str, Any]:
    return opencode.paths(refresh=True)

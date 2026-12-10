"""Project directory registry.

AgentBoard can manage several project folders at once. OpenCode still resolves
project-level agents / skills from each project's own ``.opencode`` directory;
AgentBoard only keeps the list and the currently active project.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, Query

from agentboard.api.deps import get_generation_jobs, get_opencode, get_settings
from agentboard.config import Settings
from agentboard.schemas import (
    ActiveProjectPayload,
    ProjectPayload,
    ProjectSyncPayload,
    ProjectUpdatePayload,
)
from agentboard.services.generation_jobs import GenerationJobStore
from agentboard.services.opencode import OpenCodeService

router = APIRouter(prefix="/projects", tags=["projects"])


def _state(settings: Settings) -> dict[str, Any]:
    return {
        "projects": settings.projects_with_status(),
        "activeProjectId": settings.active_project_id,
    }


def _pick_with_pywebview() -> str | None:
    import webview

    windows = getattr(webview, "windows", [])
    if not windows:
        raise RuntimeError("no pywebview window")
    result = windows[0].create_file_dialog(webview.FOLDER_DIALOG)
    if not result:
        return ""
    if isinstance(result, (list, tuple)):
        result = result[0] if result else ""
    return str(result or "").strip()


def _pick_with_tkinter() -> str:
    import tkinter as tk
    from tkinter import filedialog

    root = tk.Tk()
    root.withdraw()
    root.attributes("-topmost", True)
    try:
        return str(filedialog.askdirectory(title="选择项目目录") or "").strip()
    finally:
        root.destroy()


@router.get("")
def list_projects(
    settings: Settings = Depends(get_settings),
    opencode: OpenCodeService = Depends(get_opencode),
) -> dict[str, Any]:
    opencode.ensure_project_state()
    return _state(settings)


@router.post("")
def create_project(
    payload: ProjectPayload,
    settings: Settings = Depends(get_settings),
    opencode: OpenCodeService = Depends(get_opencode),
) -> dict[str, Any]:
    project = settings.add_project(payload.path, payload.name)
    opencode.ensure_project_state()
    reload_result = None
    if settings.active_project_id == project["id"]:
        reload_result = opencode.activate_project(project["id"])
    state = _state(settings)
    state["ok"] = True
    state["project"] = project
    if reload_result is not None:
        state["reload"] = reload_result
    return state


# Static routes must be registered before ``/{project_id}``. Starlette matches
# the path first; otherwise POST /projects/pick would hit the PUT/DELETE route
# for /{project_id} and return 405 Method Not Allowed.
@router.post("/active")
def activate_project(
    payload: ActiveProjectPayload,
    settings: Settings = Depends(get_settings),
    opencode: OpenCodeService = Depends(get_opencode),
) -> dict[str, Any]:
    reload_result = opencode.activate_project(payload.projectId)
    state = _state(settings)
    state["ok"] = True
    state["project"] = settings.project_by_id(payload.projectId)
    state["reload"] = reload_result
    return state


@router.post("/pick")
def pick_project_folder() -> dict[str, str]:
    try:
        path = _pick_with_pywebview()
    except Exception:  # noqa: BLE001 - browser mode / dialog unavailable
        try:
            path = _pick_with_tkinter()
        except Exception as exc:  # noqa: BLE001
            raise ValueError("当前运行模式不支持系统文件夹选择，请手动填写路径") from exc
    if not path:
        return {"path": ""}
    resolved = Path(path).expanduser().resolve()
    if not resolved.is_dir():
        raise ValueError(f"选择的路径不是目录：{resolved}")
    return {"path": str(resolved)}


@router.post("/sync/preview")
def preview_project_sync(
    payload: ProjectSyncPayload,
    settings: Settings = Depends(get_settings),
    opencode: OpenCodeService = Depends(get_opencode),
) -> dict[str, Any]:
    result = opencode.preview_project_sync(payload.projectId)
    state = _state(settings)
    state.update(result)
    return state


@router.get("/sync/jobs")
def list_sync_jobs(
    ids: str = Query(default="", description="逗号分隔的生成任务 ID"),
    jobs: GenerationJobStore = Depends(get_generation_jobs),
) -> dict[str, Any]:
    job_ids = [item.strip() for item in ids.split(",") if item.strip()]
    if not job_ids:
        return {"jobs": []}
    return {"jobs": jobs.get_many_light(job_ids)}


@router.get("/sync/jobs/{job_id}")
def get_sync_job(
    job_id: str,
    jobs: GenerationJobStore = Depends(get_generation_jobs),
) -> dict[str, Any]:
    job = jobs.get(job_id)
    if job is None:
        raise ValueError("生成任务不存在或已过期")
    return job


@router.post("/sync")
def sync_projects(
    payload: ProjectSyncPayload | None = None,
    settings: Settings = Depends(get_settings),
    opencode: OpenCodeService = Depends(get_opencode),
) -> dict[str, Any]:
    payload = payload or ProjectSyncPayload()
    if payload.projectId:
        result = opencode.sync_project(
            payload.projectId,
            overwrite=payload.overwrite,
            prune=payload.prune,
        )
        state = _state(settings)
        state.update(result)
        return state
    result = opencode.sync_all_projects(
        overwrite=payload.overwrite,
        prune=payload.prune,
    )
    state = _state(settings)
    state.update(result)
    return state


@router.put("/{project_id}")
def update_project(
    project_id: str,
    payload: ProjectUpdatePayload,
    settings: Settings = Depends(get_settings),
    opencode: OpenCodeService = Depends(get_opencode),
) -> dict[str, Any]:
    project = settings.update_project(project_id, name=payload.name, path=payload.path)
    opencode.ensure_project_state()
    reload_result = None
    if settings.active_project_id == project_id:
        reload_result = opencode.activate_project(project_id, adopt=False)
    state = _state(settings)
    state["ok"] = True
    state["project"] = project
    if reload_result is not None:
        state["reload"] = reload_result
    return state


@router.delete("/{project_id}")
def delete_project(
    project_id: str,
    settings: Settings = Depends(get_settings),
    opencode: OpenCodeService = Depends(get_opencode),
) -> dict[str, Any]:
    settings.remove_project(project_id)
    reload_result = opencode.handle_project_removed(project_id)
    state = _state(settings)
    state["ok"] = True
    if reload_result is not None:
        state["reload"] = reload_result
    return state
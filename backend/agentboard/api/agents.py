"""Agent CRUD on top of OpenCode Markdown files."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query

from agentboard.api.deps import get_generation_jobs, get_opencode
from agentboard.schemas import (
    AgentGeneratePayload,
    AgentGlobalExportPayload,
    AgentPayload,
    AgentPreview,
    RouteEvaluatePayload,
    RouteFixturesPayload,
    RoutePreviewPayload,
)
from agentboard.services.generation_jobs import GenerationJobStore
from agentboard.services.opencode import OpenCodeService

router = APIRouter(prefix="/agents", tags=["agents"])


@router.get("")
def list_agents(
    scope: str = Query(default="all"),
    projectId: str | None = Query(default=None),
    opencode: OpenCodeService = Depends(get_opencode),
) -> dict[str, Any]:
    items = opencode.list_agents()
    if scope in ("global", "project"):
        items = [item for item in items if item["scope"] == scope]
    if projectId:
        items = [item for item in items if item.get("projectId") == projectId]
    return {
        "agents": items,
        "count": len(items),
        "projects": opencode.project_scopes(),
        "directories": [
            {
                "scope": root["scope"],
                "projectId": root["projectId"],
                "projectName": root["projectName"],
                "path": str(root["base"]),
            }
            for root in opencode.agent_roots()
        ],
    }


@router.post("/preview")
def preview_agent(
    payload: AgentPreview, opencode: OpenCodeService = Depends(get_opencode)
) -> dict[str, Any]:
    return opencode.preview_agent(payload.model_dump())


@router.post("/generate")
def generate_agent(
    payload: AgentGeneratePayload, opencode: OpenCodeService = Depends(get_opencode)
) -> dict[str, Any]:
    return opencode.generate_agent_markdown(payload.model_dump())


@router.post("/generate/jobs")
def start_agent_generation(
    payload: AgentGeneratePayload,
    jobs: GenerationJobStore = Depends(get_generation_jobs),
) -> dict[str, Any]:
    return jobs.start("agent", payload.model_dump())


@router.post("/global-export")
def export_agent_global(
    payload: AgentGlobalExportPayload,
    opencode: OpenCodeService = Depends(get_opencode),
) -> dict[str, Any]:
    return opencode.export_agent_global(payload.model_dump())


@router.get("/generate/jobs/{job_id}")
def get_agent_generation(
    job_id: str, jobs: GenerationJobStore = Depends(get_generation_jobs)
) -> dict[str, Any]:
    job = jobs.get(job_id)
    if job is None:
        raise ValueError("生成任务不存在或已过期")
    return job


@router.post("")
def create_agent(
    payload: AgentPayload, opencode: OpenCodeService = Depends(get_opencode)
) -> dict[str, Any]:
    return opencode.save_agent(payload.model_dump())


@router.get("/skills")
def agent_skills(
    scope: str = Query(default="global"),
    projectId: str | None = Query(default=None),
    opencode: OpenCodeService = Depends(get_opencode),
) -> dict[str, Any]:
    items = opencode.agent_skill_options(scope, projectId)
    return {
        "skills": items,
        "count": len(items),
        "scope": scope,
        "projectId": projectId,
    }


@router.post("/route-preview")
def preview_route(
    payload: RoutePreviewPayload,
    opencode: OpenCodeService = Depends(get_opencode),
) -> dict[str, Any]:
    return opencode.preview_agent_route(payload.text, payload.projectId)


@router.post("/routes/rebuild")
def rebuild_routes(
    opencode: OpenCodeService = Depends(get_opencode),
) -> dict[str, Any]:
    return opencode.rebuild_agent_routes()


@router.get("/routes/recent")
def recent_routes(
    limit: int = Query(default=50, ge=1, le=200),
    opencode: OpenCodeService = Depends(get_opencode),
) -> dict[str, Any]:
    items, warning = opencode.recent_agent_routes(limit)
    return {"routes": items, "count": len(items), "warning": warning}


@router.get("/routes/fixtures")
def route_fixtures(
    opencode: OpenCodeService = Depends(get_opencode),
) -> dict[str, Any]:
    return opencode.route_fixtures()


@router.put("/routes/fixtures")
def save_route_fixtures(
    payload: RouteFixturesPayload,
    opencode: OpenCodeService = Depends(get_opencode),
) -> dict[str, Any]:
    return opencode.save_route_fixtures(payload.model_dump()["fixtures"])


@router.post("/routes/evaluate")
def evaluate_routes(
    payload: RouteEvaluatePayload | None = None,
    opencode: OpenCodeService = Depends(get_opencode),
) -> dict[str, Any]:
    data = payload.model_dump() if payload else {}
    return opencode.evaluate_agent_routes(
        data.get("fixtures"), data.get("projectId")
    )


@router.get("/{agent_id:path}")
def get_agent(
    agent_id: str,
    scope: str = Query(default="global"),
    projectId: str | None = Query(default=None),
    opencode: OpenCodeService = Depends(get_opencode),
) -> dict[str, Any]:
    return opencode.get_agent(agent_id, scope, projectId)


@router.delete("/{agent_id:path}")
def delete_agent(
    agent_id: str,
    scope: str = Query(default="global"),
    projectId: str | None = Query(default=None),
    opencode: OpenCodeService = Depends(get_opencode),
) -> dict[str, Any]:
    return opencode.delete_agent(agent_id, scope, projectId)

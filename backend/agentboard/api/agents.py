"""Agent CRUD on top of OpenCode Markdown files."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query

from agentboard.api.deps import get_opencode
from agentboard.schemas import AgentPayload, AgentPreview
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
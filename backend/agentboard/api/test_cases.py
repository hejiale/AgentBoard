"""Test-case library endpoints (SQLite + AI step refinement)."""

from __future__ import annotations

import re
from typing import Any

from fastapi import APIRouter, Depends, Query
from fastapi.responses import FileResponse

from agentboard.api.deps import (
    get_generation_jobs,
    get_knowledge,
    get_settings,
    get_test_case_runner,
    get_test_cases,
)
from agentboard.config import Settings
from agentboard.schemas import (
    TestCasePayload,
    TestCaseRefinePayload,
    TestCaseUpdatePayload,
)
from agentboard.services.generation_jobs import GenerationJobStore
from agentboard.services.knowledge import KnowledgeStore
from agentboard.services.test_cases import TestCaseStore
from agentboard.services.test_runner import TestCaseRunner

router = APIRouter(prefix="/test-cases", tags=["test-cases"])

SAFE_RUN_RE = re.compile(r"^run-[0-9A-Za-z._-]+$")
SAFE_ARTIFACT_RE = re.compile(r"^[0-9A-Za-z._-]+\.png$")


def _project_or_error(settings: Settings, project_id: str) -> dict[str, Any]:
    project = settings.project_by_id(project_id)
    if project is None:
        raise ValueError("项目不存在，请先在「项目」页添加项目")
    return project


@router.get("")
def list_test_cases(
    projectId: str | None = Query(default=None),
    keyword: str | None = Query(default=None),
    store: TestCaseStore = Depends(get_test_cases),
) -> dict[str, Any]:
    cases = store.list(projectId, keyword)
    return {"cases": cases, "count": len(cases)}


@router.post("")
def create_test_case(
    payload: TestCasePayload,
    settings: Settings = Depends(get_settings),
    store: TestCaseStore = Depends(get_test_cases),
    knowledge: KnowledgeStore = Depends(get_knowledge),
) -> dict[str, Any]:
    _project_or_error(settings, payload.projectId)
    case, warnings = store.create(payload.model_dump())
    try:
        knowledge.index_case(case["id"])
    except Exception:  # noqa: BLE001 - KB indexing must not block saving
        pass
    return {"ok": True, "case": case, "warnings": warnings}


@router.post("/refine/jobs")
def start_refine(
    payload: TestCaseRefinePayload,
    jobs: GenerationJobStore = Depends(get_generation_jobs),
) -> dict[str, Any]:
    return jobs.start("test_case", payload.model_dump())


@router.get("/refine/jobs/{job_id}")
def get_refine(
    job_id: str, jobs: GenerationJobStore = Depends(get_generation_jobs)
) -> dict[str, Any]:
    job = jobs.get(job_id)
    if job is None:
        raise ValueError("AI 细化任务不存在或已过期")
    return job


@router.post("/{case_id}/run")
async def run_test_case(
    case_id: str, runner: TestCaseRunner = Depends(get_test_case_runner)
) -> dict[str, Any]:
    return await runner.start(case_id)


@router.get("/{case_id}/runs")
def list_runs(
    case_id: str,
    limit: int = Query(default=50, ge=1, le=200),
    runner: TestCaseRunner = Depends(get_test_case_runner),
) -> dict[str, Any]:
    runs = runner.list_runs(case_id=case_id, limit=limit)
    return {"runs": runs, "count": len(runs)}


@router.get("/runs/{run_id}")
def get_run(
    run_id: str, runner: TestCaseRunner = Depends(get_test_case_runner)
) -> dict[str, Any]:
    if not SAFE_RUN_RE.match(run_id):
        raise ValueError("非法的执行记录 ID")
    return runner.get_run(run_id)


@router.post("/runs/{run_id}/stop")
async def stop_run(
    run_id: str,
    runner: TestCaseRunner = Depends(get_test_case_runner),
) -> dict[str, Any] | None:
    if not SAFE_RUN_RE.match(run_id):
        raise ValueError("非法的执行记录 ID")
    return await runner.stop(run_id)


@router.get("/runs/{run_id}/artifacts/{name}")
def get_run_artifact(
    run_id: str,
    name: str,
    settings: Settings = Depends(get_settings),
) -> FileResponse:
    if not SAFE_RUN_RE.match(run_id) or not SAFE_ARTIFACT_RE.match(name):
        raise ValueError("非法的执行产物路径")
    path = settings.tests_dir / run_id / name
    if not path.is_file():
        raise ValueError("执行产物不存在")
    return FileResponse(
        path,
        media_type="image/png",
        headers={"Cache-Control": "no-store"},
    )


# Dynamic routes come after /refine/jobs and /runs.
@router.get("/{case_id}")
def get_test_case(
    case_id: str, store: TestCaseStore = Depends(get_test_cases)
) -> dict[str, Any]:
    case = store.get(case_id)
    if case is None:
        raise ValueError("测试用例不存在")
    return {"case": case}


@router.put("/{case_id}")
def update_test_case(
    case_id: str,
    payload: TestCaseUpdatePayload,
    settings: Settings = Depends(get_settings),
    store: TestCaseStore = Depends(get_test_cases),
    knowledge: KnowledgeStore = Depends(get_knowledge),
) -> dict[str, Any]:
    _project_or_error(settings, payload.projectId)
    case, warnings = store.update(case_id, payload.model_dump())
    try:
        knowledge.index_case(case_id)
    except Exception:  # noqa: BLE001
        pass
    return {"ok": True, "case": case, "warnings": warnings}


@router.delete("/{case_id}")
def delete_test_case(
    case_id: str,
    store: TestCaseStore = Depends(get_test_cases),
    knowledge: KnowledgeStore = Depends(get_knowledge),
) -> dict[str, bool]:
    store.delete(case_id)
    try:
        knowledge.delete_case(case_id)
    except Exception:  # noqa: BLE001
        pass
    return {"ok": True}
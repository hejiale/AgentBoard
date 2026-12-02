"""Stdio MCP server exposing AgentBoard test cases and execution results."""

from __future__ import annotations

import asyncio
import logging
import os
import sys
from contextlib import asynccontextmanager
from typing import Any

from mcp.server.mcpserver import MCPServer

from agentboard.config import Settings
from agentboard.services.api_diagnose import resolve_project
from agentboard.services.browser import BrowserManager
from agentboard.services.knowledge import KnowledgeStore
from agentboard.services.test_cases import TestCaseStore
from agentboard.services.test_runner import TestCaseRunner

log = logging.getLogger("agentboard.mcp_test")

_settings: Settings | None = None
_store: TestCaseStore | None = None
_browser: BrowserManager | None = None
_knowledge: KnowledgeStore | None = None
_runner: TestCaseRunner | None = None


def _services() -> tuple[Settings, TestCaseStore, TestCaseRunner]:
    global _settings, _store, _browser, _knowledge, _runner
    if _settings is None:
        _settings = Settings()
    if _store is None:
        _store = TestCaseStore(_settings)
    if _browser is None:
        _browser = BrowserManager(_settings)
    if _knowledge is None:
        _knowledge = KnowledgeStore(_settings)
    if _runner is None:
        _runner = TestCaseRunner(_settings, _browser, _store, _knowledge)
    return _settings, _store, _runner


def _project_id(project_id: str | None = None) -> str:
    settings, _, _ = _services()
    explicit = project_id or os.environ.get("AGENTBOARD_PROJECT_ID") or None
    return str(resolve_project(settings, explicit)["id"])


@asynccontextmanager
async def _lifespan(_: Any):
    try:
        yield {}
    finally:
        if _runner is not None:
            await _runner.shutdown()
        if _browser is not None:
            await _browser.shutdown()


def build_server() -> MCPServer:
    server = MCPServer(
        "ab-test",
        version="0.1.0",
        instructions=(
            "AgentBoard 测试用例与执行证据。test_start_run / test_stop_run 有副作用："
            "会启动 Edge 并执行真实页面步骤；同一时间只允许一个 run。"
            "优先用 test_start_run(waitSeconds=0) 后轮询 test_wait_run。"
        ),
        lifespan=_lifespan,
    )

    @server.tool(description="列出项目测试用例。")
    def test_list_cases(
        projectId: str | None = None,
        keyword: str | None = None,
        limit: int = 50,
    ) -> dict[str, Any]:
        _, store, _ = _services()
        items = store.list(_project_id(projectId), keyword)
        return {"cases": items[: max(1, min(int(limit), 200))], "count": len(items)}

    @server.tool(description="读取测试用例详情（步骤 DSL / 描述 / 账号）。")
    def test_get_case(caseId: str) -> dict[str, Any]:
        _, store, _ = _services()
        case = store.get(caseId)
        if case is None:
            raise ValueError("测试用例不存在")
        return case

    @server.tool(description="列出执行记录（可按用例 / 项目过滤）。")
    def test_list_runs(
        caseId: str | None = None,
        projectId: str | None = None,
        limit: int = 20,
    ) -> dict[str, Any]:
        _, store, _ = _services()
        project = _project_id(projectId) if projectId else None
        return {"runs": store.list_runs(caseId, project, limit)}

    @server.tool(description="读取一次执行的完整结果（步骤 / events / 截图）。")
    def test_get_run(runId: str) -> dict[str, Any]:
        _, _, runner = _services()
        return runner.get_run(runId)

    @server.tool(description="最近一次执行结果。")
    def test_latest_run(caseId: str) -> dict[str, Any]:
        _, store, _ = _services()
        runs = store.list_runs(caseId, limit=1)
        if not runs:
            raise ValueError("该用例还没有执行记录")
        run = store.get_run(runs[0]["id"])
        if run is None:
            raise ValueError("执行记录不存在")
        return run

    @server.tool(description="启动测试用例；waitSeconds>0 时等待完成再返回。")
    async def test_start_run(caseId: str, waitSeconds: int = 0) -> dict[str, Any]:
        _, store, runner = _services()
        run = await runner.start(caseId)
        wait = max(0, min(int(waitSeconds), 600))
        if wait <= 0:
            return run
        deadline = asyncio.get_running_loop().time() + wait
        current = run
        while current.get("status") == "running":
            if asyncio.get_running_loop().time() >= deadline:
                break
            await asyncio.sleep(1)
            current = store.get_run(str(run["id"])) or current
        return current

    @server.tool(description="等待指定 run 完成（最长 600 秒）。")
    async def test_wait_run(runId: str, timeoutSeconds: int = 120) -> dict[str, Any]:
        _, store, _ = _services()
        deadline = asyncio.get_running_loop().time() + max(
            1, min(int(timeoutSeconds), 600)
        )
        current = store.get_run(runId)
        if current is None:
            raise ValueError("执行记录不存在")
        while current.get("status") == "running":
            if asyncio.get_running_loop().time() >= deadline:
                break
            await asyncio.sleep(1)
            current = store.get_run(runId) or current
        return current

    @server.tool(description="停止当前测试执行；可指定 runId，避免误停其他执行。")
    async def test_stop_run(runId: str | None = None) -> dict[str, Any]:
        _, _, runner = _services()
        run = await runner.stop(runId)
        return {
            "stopped": bool(run and run.get("status") == "cancelled"),
            "run": run,
        }

    return server


def main() -> None:
    logging.basicConfig(
        stream=sys.stderr,
        level=logging.INFO,
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
    )
    try:
        build_server().run(transport="stdio")
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
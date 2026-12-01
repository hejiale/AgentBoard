"""Stdio MCP server for read-only impact analysis."""

from __future__ import annotations

import logging
import sys
from typing import Any

from mcp.server.mcpserver import MCPServer

from agentboard.config import Settings
from agentboard.services.impact import ImpactService

log = logging.getLogger("agentboard.mcp_impact")
_service: ImpactService | None = None


def _impact() -> ImpactService:
    global _service
    if _service is None:
        _service = ImpactService(Settings())
    return _service


def build_server() -> MCPServer:
    server = MCPServer(
        "ab-impact",
        version="0.1.0",
        instructions=(
            "AgentBoard 只读影响面分析。改接口前后用 impact_api / impact_page / "
            "impact_service 查受影响页面、调用方与测试用例；排查失败用 impact_run；"
            "测试用例覆盖范围用 impact_test。"
        ),
    )

    @server.tool(description="按接口路径 / operationId / URL 分析影响面。")
    def impact_api(
        query: str,
        projectId: str | None = None,
        method: str | None = None,
    ) -> dict[str, Any]:
        return _impact().api(query, projectId, method)

    @server.tool(description="按页面文件分析会调用哪些接口、影响哪些测试与历史失败。")
    def impact_page(
        pageFile: str,
        projectId: str | None = None,
        limit: int = 100,
    ) -> dict[str, Any]:
        return _impact().page(pageFile, projectId, limit)

    @server.tool(description="按 service 文件或 service 名称分析接口与页面。")
    def impact_service(
        service: str,
        projectId: str | None = None,
        limit: int = 200,
    ) -> dict[str, Any]:
        return _impact().service(service, projectId, limit)

    @server.tool(description="分析测试用例覆盖的接口、页面与 service。")
    def impact_test(caseId: str) -> dict[str, Any]:
        return _impact().test(caseId)

    @server.tool(description="分析一次执行涉及的接口、页面与相似失败。")
    def impact_run(runId: str) -> dict[str, Any]:
        return _impact().run(runId)

    @server.tool(description="跨接口 / 测试 / 执行记录 / 知识库 / Prompt 的统一搜索。")
    def impact_search(
        query: str,
        projectId: str | None = None,
        limit: int = 10,
    ) -> dict[str, Any]:
        return _impact().search(query, projectId, limit)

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
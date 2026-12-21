"""Stdio MCP server for package.json check presets."""

from __future__ import annotations

import logging
import sys
from typing import Any

from mcp.server.mcpserver import MCPServer

from agentboard.config import Settings
from agentboard.services.checks import CheckService
from agentboard.services.guardrails import catalog as guardrail_catalog

log = logging.getLogger("agentboard.mcp_checks")
_service: CheckService | None = None


def _checks() -> CheckService:
    global _service
    if _service is None:
        _service = CheckService(Settings())
    return _service


def build_server() -> MCPServer:
    server = MCPServer(
        "ab-checks",
        version="0.1.0",
        instructions=(
            "AgentBoard 项目检查。只执行 package.json 中已有脚本，不接受任意命令。"
            "先用 checks_list 查看 lint/typecheck/build/test，再用 checks_run 执行；"
            "构建/测试会真实写文件，串行执行。"
        ),
    )

    @server.tool(description="查看项目 package.json 中可用的检查脚本。")
    def checks_list(projectId: str | None = None) -> dict[str, Any]:
        return _checks().inspect(projectId)

    @server.tool(description="执行一个 package.json 脚本并返回退出码与日志，附带 checkRunId 与结构化 failures。")
    def checks_run(
        preset: str,
        projectId: str | None = None,
        timeoutSeconds: int = 180,
    ) -> dict[str, Any]:
        return _checks().run(preset, projectId, timeoutSeconds)

    @server.tool(description="查看项目已生效的 ESLint 护栏规则目录（api-conventions / style-guard）。")
    def checks_guardrails(
        projectId: str | None = None,
    ) -> dict[str, Any]:
        service = _checks()
        return guardrail_catalog(service.settings, projectId)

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
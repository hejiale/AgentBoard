"""Stdio MCP server for the shared Edge CDP browser."""

from __future__ import annotations

import logging
import sys
from typing import Any

from mcp.server.mcpserver import MCPServer

from agentboard.config import Settings
from agentboard.services.browser import BrowserManager

log = logging.getLogger("agentboard.mcp_browser")
_browser: BrowserManager | None = None


def _browser_manager() -> BrowserManager:
    global _browser
    if _browser is None:
        _browser = BrowserManager(Settings())
    return _browser


def build_server() -> MCPServer:
    server = MCPServer(
        "ab-browser",
        version="0.1.0",
        instructions=(
            "AgentBoard 共享 Edge 调试浏览器。browser_open 会打开真实页面并截图；"
            "先 browser_status 看是否已有页面。只允许 http/https。"
            "接口报错截图优先用 ab-kb 的 kb_ocr_screenshot 做本地 OCR 与页面反查。"
        ),
    )

    @server.tool(description="查看共享 Edge 浏览器状态（CDP、当前 URL、截图数）。")
    async def browser_status() -> dict[str, Any]:
        return await _browser_manager().status()

    @server.tool(description="打开 http/https 页面，返回状态、console/网络事件和截图。")
    async def browser_open(
        url: str,
        fullPage: bool = True,
        waitMs: int = 1200,
    ) -> dict[str, Any]:
        return await _browser_manager().open(
            url,
            full_page=bool(fullPage),
            wait_ms=max(0, min(int(waitMs), 10_000)),
        )

    @server.tool(description="对当前页面重新截图并返回最新 console/网络事件。")
    async def browser_snapshot(fullPage: bool = True) -> dict[str, Any]:
        return await _browser_manager().snapshot(full_page=bool(fullPage))

    @server.tool(description="读取当前页面缓冲区中的 console / 网络事件。")
    def browser_events(limit: int = 200) -> dict[str, Any]:
        events = _browser_manager().events()
        return {"count": len(events), "events": events[-max(1, min(int(limit), 500)) :]}

    @server.tool(description="关闭共享浏览器。")
    async def browser_close() -> dict[str, Any]:
        return await _browser_manager().close()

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
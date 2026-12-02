"""Dispatch MCP server subcommands for the frozen console companion."""

from __future__ import annotations

import importlib
import sys
from typing import Sequence

MCP_SERVERS = {
    "mcp-kb": "agentboard.mcp_kb",
    "mcp-test": "agentboard.mcp_test",
    "mcp-impact": "agentboard.mcp_impact",
    "mcp-checks": "agentboard.mcp_checks",
    "mcp-browser": "agentboard.mcp_browser",
}


def dispatch(args: Sequence[str] | None = None) -> bool:
    """Run an MCP server when the first argument selects one."""
    values = list(args if args is not None else sys.argv[1:])
    if not values:
        return False
    module_name = MCP_SERVERS.get(values[0])
    if module_name is None:
        return False
    sys.argv = [sys.argv[0], *values[1:]]
    module = importlib.import_module(module_name)
    module.main()
    return True
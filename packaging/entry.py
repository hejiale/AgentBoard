"""Frozen desktop entry point for AgentBoard.

PyInstaller starts this file directly. It:
- restores stdout/stderr for windowed builds (uvicorn/logging expect streams);
- picks the existing AgentBoard data directory when the user did not set one;
- then hands over to the normal ``agentboard gui`` CLI.
"""

from __future__ import annotations

import io
import os
import sys
from pathlib import Path


def _prepare_streams() -> None:
    # Pydantic plugin discovery walks every bundled .dist-info entry point.
    # Some PyInstaller-collected metadata is not UTF-8, which crashes startup.
    os.environ.setdefault("PYDANTIC_DISABLE_PLUGINS", "1")
    if not getattr(sys, "frozen", False):
        return
    if sys.stdout is None:
        sys.stdout = io.StringIO()
    if sys.stderr is None:
        sys.stderr = io.StringIO()


def _is_cli_binary() -> bool:
    return Path(sys.executable).stem.lower().endswith("cli")


def _print_cli_usage() -> None:
    print(
        "AgentBoardCLI 是 AgentBoard 的控制台伴生程序，正常使用请启动 AgentBoard.exe。\n"
        "\n"
        "可用命令：\n"
        "  mcp-kb | mcp-test | mcp-impact | mcp-checks | mcp-browser\n"
        "  api-diagnose [图片] [--text 文本] [--json]\n"
        "  save-note --file 文件 --project 项目ID [--json]\n"
        "  api-index-scan --project 项目ID\n"
        "  serve --port 8787\n"
    )


def _prepare_home() -> None:
    if os.environ.get("AGENTBOARD_HOME"):
        return
    candidates = [
        Path(r"D:\AgentBoardData"),
        Path(os.environ.get("LOCALAPPDATA", "")) / "AgentBoard",
    ]
    for candidate in candidates:
        if candidate.is_dir():
            os.environ["AGENTBOARD_HOME"] = str(candidate)
            return


def main() -> None:
    error_log = Path(os.environ.get("TEMP", ".")) / "agentboard-client-error.log"
    try:
        error_log.write_text("starting frozen client\n", encoding="utf-8")
    except OSError:
        pass
    try:
        _prepare_streams()
        _prepare_home()
        from agentboard.cli_dispatch import dispatch

        if dispatch(sys.argv[1:]):
            return
        if _is_cli_binary() and not sys.argv[1:]:
            _print_cli_usage()
            return
        from agentboard.main import cli

        cli()
    except BaseException:
        import traceback

        try:
            error_log.write_text(traceback.format_exc(), encoding="utf-8")
        except OSError:
            pass
        raise


if __name__ == "__main__":
    main()
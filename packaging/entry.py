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
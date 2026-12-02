"""Build the frozen Windows desktop client with PyInstaller.

Run from ``scripts/build-client.ps1`` or directly:

    backend\\.venv\\Scripts\\python.exe packaging\\build_client.py

The build produces two executables sharing one ``_internal`` directory:

- ``AgentBoard.exe``     - desktop GUI (windowed)
- ``AgentBoardCLI.exe``  - console companion for api-doctor / MCP stdio
"""

from __future__ import annotations

import shutil
from pathlib import Path

import PyInstaller.__main__

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist-client"
WORK = ROOT / "build-client"
SPEC = ROOT / "packaging" / "client.spec"
TARGET = DIST / "AgentBoard"

args = [
    "--noconfirm",
    "--clean",
    f"--distpath={DIST}",
    f"--workpath={WORK}",
    str(SPEC),
]

if __name__ == "__main__":
    PyInstaller.__main__.run(args)
    if TARGET.is_dir():
        shutil.copytree(ROOT / "scripts", TARGET / "scripts", dirs_exist_ok=True)
        shutil.copytree(
            ROOT / "integrations" / "opencode-api-doctor",
            TARGET / "integrations" / "opencode-api-doctor",
            dirs_exist_ok=True,
        )
        print(f"Copied MCP wrappers and plugin into {TARGET}")
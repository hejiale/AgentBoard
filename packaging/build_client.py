"""Build the frozen Windows desktop client with PyInstaller.

Run from ``scripts/build-client.ps1`` or directly:

    backend\\.venv\\Scripts\\python.exe packaging\\build_client.py
"""

from __future__ import annotations

import os
from pathlib import Path

import PyInstaller.__main__

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
FRONTEND = ROOT / "frontend"
ENTRY = ROOT / "packaging" / "entry.py"
ICON = BACKEND / "agentboard" / "assets" / "agentboard.ico"
DIST = ROOT / "dist-client"
WORK = ROOT / "build-client"
SPEC = ROOT / "packaging"

args = [
    "--noconfirm",
    "--clean",
    "--windowed",
    "--onedir",
    "--name",
    "AgentBoard",
    f"--distpath={DIST}",
    f"--workpath={WORK}",
    f"--specpath={SPEC}",
    f"--icon={ICON}",
    f"--paths={BACKEND}",
    f"--add-data={FRONTEND / 'dist'}{os.pathsep}frontend/dist",
    f"--add-data={BACKEND / 'agentboard' / 'assets'}{os.pathsep}agentboard/assets",
    "--collect-all=rapidocr_onnxruntime",
    "--collect-all=cv2",
    "--collect-all=playwright",
    "--collect-submodules=webview",
    "--hidden-import=webview.platforms.edgechromium",
    "--hidden-import=uvicorn.logging",
    "--hidden-import=uvicorn.loops.auto",
    "--hidden-import=uvicorn.protocols.http.auto",
    "--hidden-import=uvicorn.protocols.websockets.auto",
    "--hidden-import=uvicorn.lifespan.on",
    str(ENTRY),
]

if __name__ == "__main__":
    PyInstaller.__main__.run(args)
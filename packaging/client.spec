# -*- mode: python ; coding: utf-8 -*-
"""Frozen desktop client plus its console companion for MCP / CLI."""

from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_submodules

ROOT = Path(SPECPATH).parent
BACKEND = ROOT / "backend"
FRONTEND = ROOT / "frontend"
ENTRY = ROOT / "packaging" / "entry.py"
ICON = BACKEND / "agentboard" / "assets" / "agentboard.ico"

datas = [
    (str(FRONTEND / "dist"), "frontend/dist"),
    (str(BACKEND / "agentboard" / "assets"), "agentboard/assets"),
]
binaries = []
hiddenimports = [
    "agentboard.mcp_kb",
    "agentboard.mcp_test",
    "agentboard.mcp_impact",
    "agentboard.mcp_checks",
    "agentboard.mcp_browser",
    "webview.platforms.edgechromium",
    "uvicorn.logging",
    "uvicorn.loops.auto",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.lifespan.on",
]
hiddenimports += collect_submodules("webview")
for package in ("rapidocr_onnxruntime", "cv2", "playwright"):
    package_datas, package_binaries, package_hidden = collect_all(package)
    datas += package_datas
    binaries += package_binaries
    hiddenimports += package_hidden

a = Analysis(
    [str(ENTRY)],
    pathex=[str(BACKEND)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

gui = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="AgentBoard",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=[str(ICON)],
)
cli = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="AgentBoardCLI",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=[str(ICON)],
)
coll = COLLECT(
    gui,
    cli,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name="AgentBoard",
)
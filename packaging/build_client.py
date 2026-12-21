"""Build and deploy the frozen Windows desktop client.

Builds into a temporary dist directory first. If the current client directory
is locked, falls back to copying the new files in place with robocopy. The
deployed executables are verified by SHA256 before the command succeeds.
"""

from __future__ import annotations

import hashlib
import shutil
import subprocess
from datetime import datetime
from pathlib import Path

import PyInstaller.__main__

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist-client"
TMP_DIST = ROOT / "dist-client-build"
WORK = ROOT / "build-client"
SPEC = ROOT / "packaging" / "client.spec"
TARGET = DIST / "AgentBoard"
BUILT = TMP_DIST / "AgentBoard"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _copy_aux(target: Path) -> None:
    shutil.copytree(ROOT / "scripts", target / "scripts", dirs_exist_ok=True)
    for name in (
        "opencode-shared",
        "opencode-api-doctor",
        "opencode-agent-router",
        "agent-guard",
    ):
        source = ROOT / "integrations" / name
        if source.is_dir():
            shutil.copytree(
                source,
                target / "integrations" / name,
                dirs_exist_ok=True,
            )


def _robocopy(source: Path, target: Path) -> None:
    result = subprocess.run(
        [
            "robocopy",
            str(source),
            str(target),
            "/MIR",
            "/R:1",
            "/W:1",
            "/NFL",
            "/NDL",
            "/NJH",
            "/NJS",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if result.returncode >= 8:
        raise RuntimeError(
            f"robocopy failed ({result.returncode}): {result.stdout[-1000:]}"
        )


def _deploy(expected_exe: str, expected_cli: str) -> str:
    backup = DIST / f"AgentBoard.old-{datetime.now():%Y%m%d-%H%M%S}"
    moved = False
    if TARGET.exists():
        try:
            TARGET.rename(backup)
            moved = True
        except OSError:
            moved = False

    if moved:
        try:
            BUILT.rename(TARGET)
            shutil.rmtree(backup, ignore_errors=True)
            mode = "replaced"
        except OSError:
            if not TARGET.exists() and backup.exists():
                backup.rename(TARGET)
            _robocopy(BUILT, TARGET)
            mode = "copied-in-place"
    elif TARGET.exists():
        _robocopy(BUILT, TARGET)
        mode = "copied-in-place"
    else:
        BUILT.rename(TARGET)
        mode = "moved"

    deployed_exe = TARGET / "AgentBoard.exe"
    deployed_cli = TARGET / "AgentBoardCLI.exe"
    if not deployed_exe.is_file() or not deployed_cli.is_file():
        raise RuntimeError(f"deployed executables are missing under {TARGET}")
    if _sha256(deployed_exe) != expected_exe:
        raise RuntimeError("AgentBoard.exe SHA256 mismatch after deploy")
    if _sha256(deployed_cli) != expected_cli:
        raise RuntimeError("AgentBoardCLI.exe SHA256 mismatch after deploy")
    return mode


def main() -> None:
    shutil.rmtree(TMP_DIST, ignore_errors=True)
    PyInstaller.__main__.run(
        [
            "--noconfirm",
            "--clean",
            f"--distpath={TMP_DIST}",
            f"--workpath={WORK}",
            str(SPEC),
        ]
    )
    if not (BUILT / "AgentBoard.exe").is_file():
        raise RuntimeError(f"PyInstaller did not produce {BUILT / 'AgentBoard.exe'}")

    _copy_aux(BUILT)
    expected_exe = _sha256(BUILT / "AgentBoard.exe")
    expected_cli = _sha256(BUILT / "AgentBoardCLI.exe")
    mode = _deploy(expected_exe, expected_cli)
    shutil.rmtree(TMP_DIST, ignore_errors=True)
    print(f"Deployed client ({mode}): {TARGET / 'AgentBoard.exe'}")


if __name__ == "__main__":
    main()
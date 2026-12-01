"""Local OCR for API-error screenshots.

The preferred engine is RapidOCR (PP-OCR ONNX models, Chinese + English).  The
dependency is optional: if it is not installed, the caller gets a clear
``OcrUnavailable`` error instead of breaking the whole app.
"""

from __future__ import annotations

import importlib.util
import json
import logging
import os
import shutil
import subprocess
import sys
import traceback
from pathlib import Path
from typing import Any

from agentboard.services.knowledge import redact_secrets

log = logging.getLogger("agentboard.ocr")


def _ensure_frozen_cv2() -> None:
    """Load cv2.pyd directly in PyInstaller builds.

    OpenCV's ``cv2/__init__.py`` config loader can fail in frozen builds with
    ``source code string cannot contain null bytes`` on some
    PyInstaller / Python / OpenCV combinations.  Loading the extension module
    directly bypasses that loader; RapidOCR only needs the cv2 API.
    """

    if not getattr(sys, "frozen", False) or "cv2" in sys.modules:
        return
    base = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent)) / "cv2"
    pyd = base / "cv2.pyd"
    if not pyd.is_file():
        return
    try:
        import numpy  # noqa: F401 - cv2 extension depends on numpy
        if hasattr(os, "add_dll_directory"):
            os.add_dll_directory(str(base))
        spec = importlib.util.spec_from_file_location("cv2", str(pyd))
        if spec is None or spec.loader is None:
            return
        module = importlib.util.module_from_spec(spec)
        sys.modules["cv2"] = module
        spec.loader.exec_module(module)
    except Exception:  # noqa: BLE001 - fall back to the normal importer
        log.exception("direct cv2.pyd load failed")
        sys.modules.pop("cv2", None)


class OcrUnavailable(RuntimeError):
    pass


_ENGINE: Any = None
_ENGINE_ERROR: Exception | None = None


def _debug_error(title: str) -> None:
    try:
        folder = Path(os.environ.get("AGENTBOARD_HOME", ".")) / "logs"
        folder.mkdir(parents=True, exist_ok=True)
        with (folder / "ocr-error.log").open("a", encoding="utf-8") as handle:
            handle.write(f"\n=== {title} ===\n{traceback.format_exc()}\n")
    except Exception:  # noqa: BLE001
        pass


def _load_engine() -> Any:
    global _ENGINE, _ENGINE_ERROR
    if _ENGINE is not None:
        return _ENGINE
    if _ENGINE_ERROR is not None:
        raise OcrUnavailable(str(_ENGINE_ERROR))
    _ensure_frozen_cv2()
    try:
        from rapidocr_onnxruntime import RapidOCR

        _ENGINE = RapidOCR()
        return _ENGINE
    except Exception as exc:  # noqa: BLE001 - optional dependency
        _ENGINE_ERROR = exc
        log.exception("RapidOCR load failed")
        _debug_error("RapidOCR load")
        raise OcrUnavailable(
            "本地 OCR 引擎不可用。请先安装 rapidocr_onnxruntime："
            "uv pip install --python backend/.venv/Scripts/python.exe rapidocr_onnxruntime"
        ) from exc


def _run_worker(path: Path) -> dict[str, Any] | None:
    """Fall back to another interpreter that has RapidOCR installed."""

    worker = Path(__file__).with_name("ocr_worker.py")
    candidates = [
        shutil.which("python"),
        shutil.which("python3"),
    ]
    seen: set[str] = set()
    for executable in candidates:
        if not executable:
            continue
        key = str(Path(executable).resolve()).lower()
        if key in seen or key == str(Path(sys.executable).resolve()).lower():
            continue
        seen.add(key)
        try:
            proc = subprocess.run(
                [executable, str(worker), str(path)],
                check=False,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=120,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except Exception:  # noqa: BLE001
            continue
        if proc.returncode != 0:
            continue
        try:
            return json.loads(proc.stdout)
        except json.JSONDecodeError:
            continue
    return None


def ocr_image(path: Path) -> dict[str, Any]:
    """Return ``{engine, text, lines}`` for an image path."""

    if not path.is_file():
        raise ValueError(f"截图不存在：{path}")
    try:
        engine = _load_engine()
    except OcrUnavailable:
        fallback = _run_worker(path)
        if fallback is not None:
            fallback["text"] = redact_secrets(fallback.get("text", ""))
            return fallback
        raise

    try:
        result, _elapsed = engine(str(path))
    except Exception:
        log.exception("RapidOCR inference failed")
        _debug_error("RapidOCR inference")
        raise
    lines: list[dict[str, Any]] = []
    for item in result or []:
        if not isinstance(item, (list, tuple)) or len(item) < 2:
            continue
        text = str(item[1] or "").strip()
        if not text:
            continue
        score = 0.0
        if len(item) >= 3:
            try:
                score = float(item[2])
            except (TypeError, ValueError):
                score = 0.0
        lines.append({"text": text, "score": round(score, 4)})
    text = redact_secrets("\n".join(line["text"] for line in lines))
    return {"engine": "rapidocr", "text": text, "lines": lines}
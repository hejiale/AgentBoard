"""Local OCR for API-error screenshots.

The preferred engine is RapidOCR (PP-OCR ONNX models, Chinese + English).  The
dependency is optional: if it is not installed, the caller gets a clear
``OcrUnavailable`` error instead of breaking the whole app.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from agentboard.services.knowledge import redact_secrets


class OcrUnavailable(RuntimeError):
    pass


_ENGINE: Any = None
_ENGINE_ERROR: Exception | None = None


def _load_engine() -> Any:
    global _ENGINE, _ENGINE_ERROR
    if _ENGINE is not None:
        return _ENGINE
    if _ENGINE_ERROR is not None:
        raise OcrUnavailable(str(_ENGINE_ERROR))
    try:
        from rapidocr_onnxruntime import RapidOCR

        _ENGINE = RapidOCR()
        return _ENGINE
    except Exception as exc:  # noqa: BLE001 - optional dependency
        _ENGINE_ERROR = exc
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

    result, _elapsed = engine(str(path))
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
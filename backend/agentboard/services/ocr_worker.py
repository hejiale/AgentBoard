"""Standalone RapidOCR worker used when AgentBoard's venv lacks the engine.

Usage: ``python ocr_worker.py <image>`` -> JSON on stdout.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path


def main() -> int:
    if len(sys.argv) != 2:
        print("usage: ocr_worker.py <image>", file=sys.stderr)
        return 2
    path = Path(sys.argv[1])
    if not path.is_file():
        print("image not found", file=sys.stderr)
        return 2
    try:
        from rapidocr_onnxruntime import RapidOCR
    except Exception as exc:  # noqa: BLE001
        print(f"rapidocr unavailable: {exc}", file=sys.stderr)
        return 3
    try:
        engine = RapidOCR()
        result, _elapsed = engine(str(path))
    except Exception as exc:  # noqa: BLE001
        print(f"ocr failed: {exc}", file=sys.stderr)
        return 4
    lines = []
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
    payload = {
        "engine": "rapidocr",
        "text": "\n".join(line["text"] for line in lines),
        "lines": lines,
    }
    print(json.dumps(payload, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
"""Tolerant reads for files that may come back as a broken byte stream.

Windows DLP / EDR drivers sometimes hand an unsigned frozen client an
*encrypted* stream for a plain UTF-8 file, while the signed ``type`` builtin
still reads the real bytes. Decoding such a stream with ``encoding="utf-8"``
raises ``UnicodeDecodeError``, which is **not** an ``OSError`` and therefore
escapes ``except (OSError, json.JSONDecodeError)`` — one unreadable sidecar used
to turn the whole dashboard into ``'utf-8' codec can't decode byte 0x88 ...``.

Every read that feeds a page goes through these helpers so a single damaged
file degrades to defaults instead of failing the request.
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any

from agentboard.services.text_clean import strip_control_chars

#: UTF-8 first, then the GB18030 fallback used for files written by older tools.
_ENCODINGS = ("utf-8-sig", "utf-8", "gb18030")
_CHUNK = 256 * 1024


def _decode(raw: bytes) -> str | None:
    for encoding in _ENCODINGS:
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return None


def _read_via_type(path: Path) -> bytes:
    """Read through the signed ``type`` builtin to bypass a broken DLP stream."""

    if os.name != "nt":
        return b""
    try:
        proc = subprocess.run(
            ["cmd", "/c", "type", str(path)],
            capture_output=True,
            timeout=5,
            check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.SubprocessError):
        return b""
    return proc.stdout if proc.returncode == 0 else b""


def read_bytes_safe(path: Path) -> bytes:
    """Read a file, trimming the stale tail Windows stream metadata can report."""

    chunks: list[bytes] = []
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(_CHUNK)
            if not chunk:
                break
            chunks.append(chunk)
    data = b"".join(chunks)
    try:
        size = path.stat().st_size
    except OSError:
        return data
    if size >= 0 and len(data) > size:
        return data[:size]
    return data


def read_text_safe(path: Path, *, default: str = "") -> str:
    """Never raise on a bad byte stream; fall back to ``type`` then replacement."""

    try:
        raw = read_bytes_safe(path)
    except OSError:
        return default
    text = _decode(raw) if raw else ""
    if text is None:
        text = _decode(_read_via_type(path))
    if text is None:
        text = raw.decode("utf-8", errors="replace")
    return strip_control_chars(text)


def read_json_safe(path: Path) -> Any:
    """Parse JSON from a possibly broken stream; ``None`` when it is unusable."""

    text = read_text_safe(path)
    if not text.strip():
        return None
    try:
        return json.loads(text)
    except ValueError:
        return None


def read_json_object(path: Path) -> dict[str, Any] | None:
    data = read_json_safe(path)
    return data if isinstance(data, dict) else None

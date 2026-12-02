"""Sanitising helpers for text that crosses CLI, JSON and file boundaries."""

from __future__ import annotations

import re
from typing import Final

#: NUL and the C0 controls that never belong in markdown or JSON text.
#: ``\t`` (09), ``\n`` (0a) and ``\r`` (0d) are intentionally preserved.
_CONTROL_CHARS: Final = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
#: Replacement characters pile up when bytes are decoded with the wrong codec.
_REPLACEMENT_CHARS: Final = re.compile("\ufffd")


def strip_control_chars(text: str) -> str:
    """Remove NUL and other invisible control characters.

    ``subprocess`` on Windows refuses arguments containing ``\\x00`` with
    ``ValueError: embedded null character``. A single corrupt byte in a saved
    agent body must not take down prompt generation, so every CLI argument and
    every body read from disk goes through this helper.
    """

    if not text:
        return text
    return _CONTROL_CHARS.sub("", text)


def looks_corrupted(text: str, *, min_length: int = 20, threshold: float = 0.1) -> bool:
    """True when a body is mostly ``U+FFFD`` left over from a broken decode."""

    stripped = text.strip()
    if len(stripped) < min_length:
        return False
    return len(_REPLACEMENT_CHARS.findall(stripped)) / len(stripped) >= threshold

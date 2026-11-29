"""Bytes -> text, honestly: UTF-8 first, cp1252 fallback, and say so when the label lied."""

from __future__ import annotations

import re
from typing import Optional

_DECLARED = re.compile(rb"charset\s*=\s*[\"']?([A-Za-z0-9_\-]+)", re.I)
_UTF8_NAMES = {"utf-8", "utf8", "us-ascii", "ascii"}


class UnreadableDocument(Exception):
    """Raised with a plain-language reason; the file goes to quarantine and a review item is created."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def declared_charset(data: bytes) -> Optional[str]:
    m = _DECLARED.search(data[:2048])
    return m.group(1).decode("ascii").lower() if m else None


def looks_binary(data: bytes) -> bool:
    if not data:
        return False
    if b"\x00" in data[:8192]:
        return True
    sample = data[:8192]
    control = sum(1 for b in sample if b < 32 and b not in (9, 10, 13, 12))
    return control / len(sample) > 0.10


def decode_bytes(data: bytes, declared: Optional[str] = None) -> tuple[str, str, set[str], list[str]]:
    """Return (text, encoding_used, flags, notes)."""
    flags: set[str] = set()
    notes: list[str] = []
    if looks_binary(data):
        raise UnreadableDocument("This file isn't text. It looks like binary data, so I couldn't read it.")
    declared = (declared or "").lower() or None
    if data.startswith(b"\xef\xbb\xbf"):
        data = data[3:]
    try:
        text = data.decode("utf-8")
        if declared and declared not in _UTF8_NAMES and any(b > 127 for b in data):
            # Valid UTF-8 but labelled otherwise: trust the bytes, note the label.
            flags.add("encoding_mismatch")
            notes.append(f"The file says it is {declared} but it is actually UTF-8.")
        return text, "utf-8", flags, notes
    except UnicodeDecodeError:
        pass
    target = declared if declared and declared not in _UTF8_NAMES else "cp1252"
    try:
        text = data.decode(target, errors="replace")
    except LookupError:
        target = "cp1252"
        text = data.decode(target, errors="replace")
    if declared in _UTF8_NAMES or declared is None:
        flags.add("encoding_mismatch")
        label = f"says it is {declared}" if declared else "has no character-set label"
        notes.append(f"The file {label} but isn't valid UTF-8; I read it as {target}. Amounts and names may be garbled, so I double-check them.")
    if "�" in text:
        flags.add("undecodable_bytes")
        notes.append("Some characters couldn't be decoded.")
    return text, target, flags, notes

"""Normalise untrusted text before anything reads it: NFKC, strip invisible/bidi controls, cap length."""

from __future__ import annotations

import re
import unicodedata

MAX_CHARS = 20_000

# Zero-width and bidirectional controls used to hide or reorder text.
_INVISIBLE = re.compile("[​-‏‪-‮⁠-⁤⁦-⁩﻿­]")
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def sanitise(text: str, max_chars: int = MAX_CHARS) -> tuple[str, set[str]]:
    flags: set[str] = set()
    if _INVISIBLE.search(text):
        flags.add("invisible_characters")
    text = unicodedata.normalize("NFKC", text)
    text = _INVISIBLE.sub("", text)
    text = _CONTROL.sub("", text)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    if len(text) > max_chars:
        text = text[:max_chars] + "\n[... truncated: the document was too long to read in full ...]"
        flags.add("truncated")
    return text, flags


def normalise_address(addr: str) -> str:
    """Canonical form for exact email matching (homoglyphs stay different, which is the point)."""
    return unicodedata.normalize("NFKC", _INVISIBLE.sub("", addr)).strip().lower()

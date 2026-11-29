"""JSON checks: recover what's usable from a truncated file, and spot bad values in record lists.

Deterministic. A broken file isn't thrown away: every *complete* record before the break is kept and
the reader is told exactly where the file stops. Values that can't be right (letters inside a year,
years in the future, the same ID twice) are listed so a person knows which fields not to trust.
"""

from __future__ import annotations

import json
import re
from datetime import date
from typing import Any, Optional

_DECODER = json.JSONDecoder()
_YEAR_KEY = re.compile(r"(^|_)(year|yr)$|date|published", re.I)
_ID_KEY = re.compile(r"(^|_)id$|^doi$|^isbn$", re.I)
_LOOKALIKE_YEAR = re.compile(r"^(?=.*\d)[0-9OoIl]{4}$")


def recover_records(text: str) -> tuple[list[Any], Optional[str]]:
    """Complete elements of the first JSON array in a broken document, and where it broke."""
    start = text.find("[")
    if start < 0:
        return [], None
    i, out = start + 1, []
    n = len(text)
    while i < n:
        while i < n and text[i] in " \t\r\n,":
            i += 1
        if i >= n or text[i] == "]":
            break
        try:
            value, end = _DECODER.raw_decode(text, i)
        except json.JSONDecodeError:
            line = text.count("\n", 0, i) + 1
            return out, f"the file is cut off or broken at line {line}, after {len(out)} complete record(s)"
        out.append(value)
        i = end
    return out, None


def find_bad_values(records: list[Any], today: date) -> list[str]:
    """Plain-English problems, each naming the record and field."""
    problems: list[str] = []
    seen_ids: dict[tuple[str, str], int] = {}
    for n, rec in enumerate(records, start=1):
        if not isinstance(rec, dict):
            continue
        label = next((str(rec[k]) for k in rec if _ID_KEY.search(k) and rec[k] not in (None, "")), f"record {n}")
        for key, value in rec.items():
            if _ID_KEY.search(key) and value not in (None, ""):
                prev = seen_ids.get((key, str(value)))
                if prev:
                    problems.append(f"{key} {value} appears twice (records {prev} and {n})")
                else:
                    seen_ids[(key, str(value))] = n
            if _YEAR_KEY.search(key) and isinstance(value, (str, int)):
                s = str(value).strip()
                if _LOOKALIKE_YEAR.match(s) and not s.isdigit():
                    problems.append(f"{label}: {key} is \"{s}\", which has letters in a number")
                    continue
                m = re.match(r"^(\d{4})\b", s)
                if m and int(m.group(1)) > today.year:
                    problems.append(f"{label}: {key} {m.group(1)} is in the future")
    return problems

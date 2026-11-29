"""Line-item arithmetic on printed tables: unit price × quantity must equal the line total.

Works on any table that reaches the reader as rows of cells separated by " | " (HTML tables are
rendered that way; Markdown tables already are). Deterministic: a mismatch is reported with the
numbers, never corrected.
"""

from __future__ import annotations

import re
from typing import Optional

TOL = 0.011
_PRICE = re.compile(r"\b(unit\s*price|price\s*each|each|unit\s*cost|price|rate)\b", re.I)
_QTY = re.compile(r"\b(qty|quantity|units|no\.?|count)\b", re.I)
_TOTAL = re.compile(r"\b(total|line\s*total|amount|subtotal|cost)\b", re.I)


def _cells(line: str) -> list[str]:
    s = line.strip().strip("|")
    return [c.strip() for c in s.split("|")]


def _num(cell: str) -> Optional[float]:
    m = re.fullmatch(r"[£$€]?\s*(-?[\d,]*\.?\d+)\s*(?:[£$€]|gbp|usd|eur)?", cell.strip(), re.I)
    if not m:
        return None
    try:
        return float(m.group(1).replace(",", ""))
    except ValueError:
        return None


def _columns(header: list[str]) -> Optional[tuple[int, int, int]]:
    price = qty = total = None
    for i, h in enumerate(header):
        if total is None and _TOTAL.search(h) and not _PRICE.search(h):
            total = i
        elif price is None and _PRICE.search(h):
            price = i
        elif qty is None and _QTY.search(h):
            qty = i
    if None in (price, qty, total):
        return None
    return price, qty, total  # type: ignore[return-value]


def line_total_mismatches(text: str) -> list[str]:
    problems: list[str] = []
    cols: Optional[tuple[int, int, int]] = None
    width = 0
    for line in text.splitlines():
        if line.count("|") < 2 and not (line.count("|") >= 1 and cols):
            cols = None  # table ended
            continue
        cells = _cells(line)
        if all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c):
            continue  # markdown separator row
        found = _columns(cells)
        if found and all(_num(c) is None for c in cells):
            cols, width = found, len(cells)
            continue
        if not cols or len(cells) != width:
            continue
        p, q, t = (_num(cells[i]) for i in cols)
        if p is None or q is None or t is None:
            continue
        if abs(p * q - t) > TOL:
            label = next((c for i, c in enumerate(cells) if i not in cols and c), "a row")
            problems.append(f"{label}: {cells[cols[0]]} × {cells[cols[1]]} is {p * q:.2f}, but the table says {cells[cols[2]]}")
    return problems

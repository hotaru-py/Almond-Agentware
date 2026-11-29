"""Row-level CSV validation. Bad rows are reported with a reason, never silently "fixed".

Parsing is line by line on purpose: one unterminated quote must not swallow the rest of the file.
(Bank and sensor exports don't use multi-line fields.)
"""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional

_TOTAL_WORDS = {"total", "totals", "subtotal", "sum", "grand total", "balance", "closing balance"}
_NUM = re.compile(r"^[-+]?[£$€]?\s*-?[\d,]*\.?\d+$")


@dataclass
class CsvResult:
    header: list[str]
    delimiter: str
    rows: list[dict] = field(default_factory=list)
    bad_rows: list[dict] = field(default_factory=list)  # {line, raw, reason}
    notes: list[str] = field(default_factory=list)
    declared_total: Optional[float] = None
    computed_total: Optional[float] = None

    @property
    def has_issues(self) -> bool:
        return bool(self.bad_rows or self.notes)


def _parse_number(s: str) -> Optional[float]:
    s = s.strip().replace(" ", "")
    if not s or not _NUM.match(s):
        return None
    neg = s.startswith("-") or "-" in s[:3]
    try:
        v = float(re.sub(r"[^\d.]", "", s))
    except ValueError:
        return None
    return -v if neg else v


def _parse_when(s: str) -> Optional[datetime]:
    s = s.strip()
    for fmt in ("%Y-%m-%d", "%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M", "%d/%m/%Y", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).replace(tzinfo=None)
    except ValueError:
        return None


def _is_date_col(name: str) -> bool:
    return bool(re.search(r"date|time|timestamp|when", name, re.I))


def _is_amount_col(name: str) -> bool:
    return bool(re.search(r"amount|value|price|cost|total|temp|balance|gbp|usd|eur", name, re.I))


def check_csv(text: str) -> CsvResult:
    lines = [ln for ln in text.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    while lines and not lines[-1].strip():
        lines.pop()
    if not lines:
        return CsvResult(header=[], delimiter=",", notes=["The file is empty."])
    head = lines[0]
    delimiter = ";" if head.count(";") > head.count(",") else ","
    header = next(csv.reader([head], delimiter=delimiter))
    header = [h.strip() for h in header]
    res = CsvResult(header=header, delimiter=delimiter)
    id_col = header[0] if header and re.search(r"id$|^id|ref", header[0], re.I) else None
    seen_ids: dict[str, int] = {}
    date_cols = [h for h in header if _is_date_col(h)]
    amount_cols = [h for h in header if _is_amount_col(h)]
    prev_when: Optional[datetime] = None
    dupes: list[str] = []
    out_of_order = 0

    for n, raw in enumerate(lines[1:], start=2):
        if not raw.strip():
            continue
        other = ";" if delimiter == "," else ","
        try:
            cells = next(csv.reader([raw], delimiter=delimiter, strict=True))
        except csv.Error:
            res.bad_rows.append({"line": n, "raw": raw, "reason": "has an unclosed quote mark"})
            continue
        if len(cells) == 1 and other in raw:
            res.bad_rows.append({"line": n, "raw": raw, "reason": f"uses '{other}' instead of '{delimiter}' between values"})
            continue
        first = cells[0].strip().lower() if cells else ""
        if first in _TOTAL_WORDS:
            for c in cells[1:]:
                v = _parse_number(c)
                if v is not None:
                    res.declared_total = v
            continue
        if len(cells) != len(header):
            res.bad_rows.append({"line": n, "raw": raw, "reason": f"has {len(cells)} values but the header has {len(header)}"})
            continue
        row = {h: c.strip() for h, c in zip(header, cells)}
        problem = None
        for col in date_cols:
            if row[col] and _parse_when(row[col]) is None:
                problem = f"has an impossible or unreadable date in '{col}' ({row[col]})"
                break
        if not problem:
            for col in amount_cols:
                if row[col] and _parse_number(row[col]) is None:
                    problem = f"has a value in '{col}' that isn't a number ({row[col]})"
                    break
        if not problem and id_col and not row[id_col]:
            problem = f"is missing its {id_col}"
        if not problem:
            for col in header:
                v = _parse_number(row[col]) if row[col] else None
                if v is None:
                    continue
                if abs(v) in (999, 9999, 99999, 999.9, 9999.9):
                    problem = f"has {row[col]} in '{col}', which looks like an error code, not a reading"
                    break
                if re.search(r"pct|percent|humidity", col, re.I) and not 0 <= v <= 100:
                    problem = f"has an impossible percentage in '{col}' ({row[col]})"
                    break
        if problem:
            res.bad_rows.append({"line": n, "raw": raw, "reason": problem})
            continue
        if id_col and row[id_col]:
            if row[id_col] in seen_ids:
                dupes.append(f"ID {row[id_col]} appears more than once (lines {seen_ids[row[id_col]]} and {n}).")
            seen_ids.setdefault(row[id_col], n)
        if date_cols:
            when = _parse_when(row[date_cols[0]])
            if prev_when and when and when < prev_when:
                out_of_order += 1
            prev_when = when or prev_when
        res.rows.append(row)

    # A first column that repeats a lot is a grouping key (e.g. sensor_id), not a unique ID.
    unique_ids = bool(id_col) and len(dupes) <= max(2, len(res.rows) // 10)
    if unique_ids:
        res.notes.extend(dupes)
    # IDs that also appeared in broken rows.
    if unique_ids:
        for bad in res.bad_rows:
            bad_id = re.split(r"[,;]", bad["raw"])[0].strip()
            if bad_id in seen_ids:
                res.notes.append(f"ID {bad_id} appears in a broken row and again in a valid row; I used only the valid one.")
    if out_of_order:
        res.notes.append(f"{out_of_order} row(s) are out of time order.")
    for col in header:
        if re.fullmatch(r"units?", col, re.I):
            kinds = sorted({r[col] for r in res.rows if r[col]})
            if len(kinds) > 1:
                res.notes.append(f"The '{col}' column mixes units ({', '.join(kinds)}), so readings can't be compared directly.")
    money_col = next((c for c in amount_cols if re.search(r"amount|gbp|usd|eur|value", c, re.I)), None)
    if money_col:
        res.computed_total = round(sum(_parse_number(r[money_col]) or 0 for r in res.rows), 2)
        if res.declared_total is not None and abs(res.declared_total - res.computed_total) > 0.01:
            res.notes.append(f"The file's total row says {res.declared_total:.2f} but the valid rows add up to "
                             f"{res.computed_total:.2f}.")
    return res


def render_for_reader(res: CsvResult, max_rows: int = 200) -> str:
    """Compact table text for the reader, with the data-quality notes up front."""
    out = [f"CSV with columns: {', '.join(res.header)}", f"Valid rows: {len(res.rows)}; rows I could not use: {len(res.bad_rows)}"]
    for b in res.bad_rows:
        out.append(f"- Line {b['line']} skipped: it {b['reason']}.")
    for note in res.notes:
        out.append(f"- Note: {note}")
    out.append("")
    out.append(" | ".join(res.header))
    for r in res.rows[:max_rows]:
        out.append(" | ".join(r[h] for h in res.header))
    if len(res.rows) > max_rows:
        out.append(f"[... {len(res.rows) - max_rows} more rows ...]")
    return "\n".join(out)


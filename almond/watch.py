"""`almond watch`: a document landing in the inbox is the trigger.

The watcher only decides *when* to run; each run is the same unattended `run_once` as `almond run`.
Rules, all deterministic:
- A file counts once it has stopped changing (same size and mtime on two polls in a row), so a
  half-copied PDF is never read.
- A run starts only if the inbox holds something not already tried. A run moves every file it handles
  to archive/ or quarantine/, so anything left behind was already attempted and won't loop forever.
- While the kill switch is up (STOP file present), nothing runs. `almond resume` lets it continue.
"""

from __future__ import annotations

import re
from pathlib import Path

Snapshot = frozenset[tuple[str, int, int]]


def parse_interval(text: str) -> float:
    m = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*(ms|s|m|h)?\s*", text or "")
    if not m:
        raise ValueError(f"not an interval: {text!r} (use e.g. 5s, 2m, 1h)")
    value = float(m.group(1)) * {"ms": 0.001, "s": 1, "m": 60, "h": 3600}[m.group(2) or "s"]
    if value < 0.5:
        raise ValueError("interval must be at least 0.5s")
    return value


def snapshot(inbox: Path, ignore: set[str] | frozenset[str] = frozenset()) -> Snapshot:
    if not inbox.is_dir():
        return frozenset()
    out = set()
    for p in inbox.iterdir():
        if p.is_file() and not p.name.startswith(".") and p.name not in ignore:
            try:
                st = p.stat()
            except OSError:
                continue  # vanished mid-scan
            out.add((p.name, st.st_size, st.st_mtime_ns))
    return frozenset(out)


class InboxWatcher:
    def __init__(self, inbox: Path, ignore: set[str] | frozenset[str] = frozenset()):
        self.inbox, self.ignore = inbox, frozenset(ignore)
        self._last: Snapshot = frozenset()
        self._tried: set[tuple[str, int, int]] = set()

    def poll(self, *, stopped: bool = False) -> list[str]:
        """Call once per interval. Returns the names to process now, or [] to keep waiting."""
        snap = snapshot(self.inbox, self.ignore)
        settled = snap == self._last
        self._last = snap
        if stopped or not snap or not settled:
            return []
        fresh = snap - self._tried
        if not fresh:
            return []
        return sorted(name for name, _, _ in fresh)

    def mark_tried(self) -> None:
        """After a run, remember what was in the inbox so leftovers don't trigger a loop."""
        self._tried |= snapshot(self.inbox, self.ignore)
        self._last = frozenset()

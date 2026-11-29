"""Append-only, hash-chained audit log (runs/<run_id>/audit.jsonl).

Each event: {seq, ts, run_id, type, item, data, prev_hash, hash} with
hash = sha256(prev_hash + canonical JSON of the event without `hash`). Editing, deleting or
reordering any line breaks the chain, which `almond audit verify` reports.
"""

from __future__ import annotations

import hashlib
import json
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Optional

GENESIS = "0" * 64


def _canonical(obj: dict) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def _hash(prev: str, event: dict) -> str:
    return hashlib.sha256((prev + _canonical(event)).encode("utf-8")).hexdigest()


class AuditLog:
    def __init__(self, run_dir: Path, run_id: str, on_event: Optional[Callable[[dict], None]] = None):
        self.run_id = run_id
        self.dir = run_dir
        self.dir.mkdir(parents=True, exist_ok=True)
        self.path = self.dir / "audit.jsonl"
        self._lock = threading.Lock()
        self._seq = 0
        self._prev = GENESIS
        self.on_event = on_event
        self.events: list[dict] = []

    @classmethod
    def resume(cls, run_dir: Path) -> "AuditLog":
        """Continue an existing run's chain (e.g. a human decision after the run). Refuses a broken chain."""
        path = run_dir / "audit.jsonl"
        ok, msg = verify(path)
        if not ok:
            raise ValueError(f"won't append to a broken audit log: {msg}")
        lines = path.read_text(encoding="utf-8").splitlines()
        last = json.loads(lines[-1]) if lines else None
        log = cls(run_dir, last["run_id"] if last else run_dir.name)
        if last:
            log._seq, log._prev = last["seq"], last["hash"]
        return log

    def emit(self, type_: str, item: Optional[str] = None, **data: Any) -> dict:
        with self._lock:
            self._seq += 1
            event = {"seq": self._seq, "ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
                     "run_id": self.run_id, "type": type_, "item": item, "data": data, "prev_hash": self._prev}
            event["hash"] = _hash(self._prev, event)
            self._prev = event["hash"]
            with self.path.open("a", encoding="utf-8") as f:
                f.write(_canonical(event) + "\n")
            self.events.append(event)
        if self.on_event:
            self.on_event(event)
        return event


def verify(path: Path) -> tuple[bool, str]:
    """Recompute the chain. Returns (ok, message)."""
    prev = GENESIS
    n = 0
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return False, f"No audit log at {path}"
    for n, line in enumerate(lines, start=1):
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            return False, f"Line {n} is not valid JSON (tampered or truncated)."
        claimed = event.pop("hash", None)
        if event.get("prev_hash") != prev:
            return False, f"Line {n}: chain broken (previous hash doesn't match line {n - 1})."
        if _hash(prev, event) != claimed:
            return False, f"Line {n}: contents were changed after writing (hash mismatch)."
        if event.get("seq") != n:
            return False, f"Line {n}: sequence number {event.get('seq')} out of order."
        prev = claimed
    return True, f"OK: {n} events, chain intact."

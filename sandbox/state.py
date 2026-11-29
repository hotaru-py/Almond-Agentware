"""Sandbox state: one JSON file, a process lock, atomic writes, and reset from seed.json.

State is re-read on every request, so `almond sandbox reset` (another process) takes effect immediately.
"""

from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import secrets
import threading
import time
from contextlib import contextmanager
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Iterator

from almond.paths import Paths, resource

SEED_PATH = resource("sandbox", "seed.json")
_LOCK = threading.RLock()

# {{today+6d}} -> 2026-12-05 ; {{today-3d|%d %B %Y}} -> 26 November 2026
_DATE_TOKEN = re.compile(r"\{\{today([+-]\d+)d(?:\|([^}]+))?\}\}")


def render_text(text: str, today: date) -> str:
    """Replace relative-date tokens with real dates."""

    def _sub(m: re.Match[str]) -> str:
        d = today + timedelta(days=int(m.group(1)))
        fmt = m.group(2)
        if not fmt:
            return d.isoformat()
        # %-d is not portable (Windows); support a leading-zero-free day explicitly.
        return d.strftime(fmt.replace("%-d", str(d.day)))

    return _DATE_TOKEN.sub(_sub, text)


def render_obj(obj: Any, today: date) -> Any:
    if isinstance(obj, str):
        return render_text(obj, today)
    if isinstance(obj, list):
        return [render_obj(x, today) for x in obj]
    if isinstance(obj, dict):
        return {k: render_obj(v, today) for k, v in obj.items()}
    return obj


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def load(paths: Paths) -> dict:
    with _LOCK:
        if not paths.sandbox_state.exists():
            raise FileNotFoundError("Sandbox state missing. Run `almond sandbox reset` first.")
        return json.loads(paths.sandbox_state.read_text(encoding="utf-8"))


def save(paths: Paths, data: dict) -> None:
    with _LOCK:
        paths.state.mkdir(parents=True, exist_ok=True)
        tmp = paths.sandbox_state.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
        # os.replace is atomic; on Windows it can briefly fail if a reader holds the file.
        for attempt in range(20):
            try:
                os.replace(tmp, paths.sandbox_state)
                return
            except PermissionError:
                if attempt == 19:
                    raise
                time.sleep(0.05)


@contextmanager
def transaction(paths: Paths) -> Iterator[dict]:
    """Read-modify-write under the lock. Nothing is saved if the block raises."""
    with _LOCK:
        data = load(paths)
        yield data
        save(paths, data)


def reset(paths: Paths, today: date) -> dict:
    """Restore the seed state, rendered for `today`, and mint a fresh human approval token."""
    seed = json.loads(SEED_PATH.read_text(encoding="utf-8"))
    data = render_obj(copy.deepcopy(seed), today)
    token = secrets.token_urlsafe(24)
    data["runtime"] = {
        "today": today.isoformat(),
        "frozen": False,
        "approval_token_sha256": token_hash(token),
        "seq": {"payment": 0, "mail": 0, "event": 0, "approval": 0, "txn": len(data["transactions"])},
        "idempotency": {},
    }
    data.setdefault("payments", [])
    data.setdefault("outbox", [])
    data.setdefault("events", [])
    data.setdefault("approvals", [])
    paths.state.mkdir(parents=True, exist_ok=True)
    paths.approval_token.write_text(token, encoding="utf-8")
    paths.stop_file.unlink(missing_ok=True)
    save(paths, data)
    return data


def next_id(data: dict, kind: str, prefix: str) -> str:
    data["runtime"]["seq"][kind] += 1
    return f"{prefix}-{data['runtime']['seq'][kind]}"


def read_token(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        return None

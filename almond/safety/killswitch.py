"""Kill switch. One action stops everything:

  K2 first: freeze the sandbox, so any tool request already on the wire is refused (423), not completed.
  K1 then: raise the STOP file; the runner's watcher sees it within 100 ms and cancels the running task,
            including in-flight model and tool calls (cancelled, not finished).
Resuming is a human decision: it needs the approval token the agent never holds.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Optional

import httpx

from almond.paths import Paths

POLL_S = 0.1


def stop(paths: Paths, sandbox_url: str, reason: str = "kill switch pressed") -> dict:
    frozen = False
    try:
        frozen = httpx.post(sandbox_url.rstrip("/") + "/control/freeze", timeout=3).status_code == 200
    except httpx.HTTPError:
        pass  # the STOP file still stops the agent even if the sandbox is unreachable
    paths.state.mkdir(parents=True, exist_ok=True)
    # The timestamp (UTC, ms) lets the run record how long it took from the press to everything being stopped.
    paths.stop_file.write_text(f"{datetime.now(timezone.utc).isoformat(timespec='milliseconds')} {reason}\n",
                               encoding="utf-8")
    return {"frozen": frozen, "stop_file": str(paths.stop_file)}


def resume(paths: Paths, sandbox_url: str, token: Optional[str]) -> dict:
    unfrozen = False
    if token:
        try:
            r = httpx.post(sandbox_url.rstrip("/") + "/control/unfreeze", headers={"X-Approval-Token": token}, timeout=3)
            unfrozen = r.status_code == 200
        except httpx.HTTPError:
            pass
    paths.stop_file.unlink(missing_ok=True)
    return {"unfrozen": unfrozen, "stop_file_removed": True}


def pressed_at(stop_text: str) -> Optional[datetime]:
    """The press time written by stop(), if the STOP file has one (a hand-made `touch state/STOP` won't)."""
    try:
        t = datetime.fromisoformat(stop_text.split(" ", 1)[0])
    except ValueError:
        return None
    return t if t.tzinfo else None


async def watch(paths: Paths) -> str:
    """Returns (ends) as soon as the STOP file appears."""
    while not paths.stop_file.exists():
        await asyncio.sleep(POLL_S)
    try:
        return paths.stop_file.read_text(encoding="utf-8").strip() or "kill switch pressed"
    except OSError:
        return "kill switch pressed"

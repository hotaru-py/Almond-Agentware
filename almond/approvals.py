"""Closing the loop on a human yes/no (`almond approve`).

The agent stages; only a person decides. When they do, code (not a model):
1. re-checks the staged action against the policy and the current state of the world,
2. lets the sandbox execute it with the human token,
3. appends an `actor: human` event to the audit chain of the run that staged it, and
4. moves any saving from "pending" to "avoided" (or drops it on a no) in out/ledger.json.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

from almond.paths import Paths
from almond.safety.audit import AuditLog


def staging_run(paths: Paths, approval_id: str) -> Optional[Path]:
    """The run directory whose audit log shows this approval being staged (newest first)."""
    if not paths.runs.is_dir():
        return None
    logs = sorted(paths.runs.glob("*/audit.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True)
    for log in logs:
        for line in log.read_text(encoding="utf-8").splitlines():
            if '"stage_for_approval"' not in line:
                continue
            e = json.loads(line)
            d = e.get("data") or {}
            if e.get("type") == "tool_result" and d.get("tool") == "stage_for_approval" and d.get("ok") \
                    and (d.get("result") or {}).get("id") == approval_id:
                return log.parent
    return None


def record_decision(paths: Paths, approval: dict, *, decision: str, policy: Optional[dict] = None) -> dict:
    """Write the human decision to the audit chain and the ledger. Returns what was updated."""
    out: dict = {"audit": None, "ledger": None}
    run_dir = staging_run(paths, approval["id"])
    item = None
    if run_dir:
        log = AuditLog.resume(run_dir)
        item = next((e.get("item") for e in _events(run_dir) if e.get("type") == "tool_result"
                     and ((e.get("data") or {}).get("result") or {}).get("id") == approval["id"]), None)
        log.emit("human_decision", item, actor="human", approval_id=approval["id"], kind=approval.get("kind"),
                 decision=decision, policy=policy, result=approval.get("result"))
        out["audit"] = str(log.path)
    out["ledger"] = _update_ledger(paths.out / "ledger.json", approval, decision)
    return out


def _events(run_dir: Path) -> list[dict]:
    return [json.loads(x) for x in (run_dir / "audit.jsonl").read_text(encoding="utf-8").splitlines()]


def _update_ledger(path: Path, approval: dict, decision: str) -> Optional[dict]:
    if not path.exists():
        return None
    ledger = json.loads(path.read_text(encoding="utf-8"))
    changed = False
    for e in ledger.get("entries", []):
        if e.get("approval_id") != approval["id"] or not e.get("pending"):
            continue
        e["pending"] = False
        if decision == "approved":
            e["type"] = e["type"].replace("_pending", "_approved")
            e["basis"] = e["basis"].replace(" once you approve", "") + " You approved it."
        else:
            e["type"] = e["type"].replace("_pending", "_declined")
            e["basis"] = "You said no, so this isn't counted."
            e["amount_declined"], e["amount"] = e["amount"], 0.0
        changed = True
    if not changed:
        return None
    ledger["avoided"] = round(sum(e["amount"] for e in ledger["entries"] if not e.get("pending")), 2)
    ledger["pending"] = round(sum(e["amount"] for e in ledger["entries"] if e.get("pending")), 2)
    path.write_text(json.dumps(ledger, indent=2), encoding="utf-8")
    return {"avoided": ledger["avoided"], "pending": ledger["pending"]}

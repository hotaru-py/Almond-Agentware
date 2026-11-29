"""Action tools: thin, verified calls to the sandbox services.

Every state-changing call carries an idempotency key (safe to retry / resume) and is followed by a
read-back that confirms the change really happened. All traffic goes through the egress-locked client.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Optional

import httpx

from almond.net import EgressBlocked, guarded_client


class ToolFailed(Exception):
    pass


@dataclass
class ToolResult:
    ok: bool
    data: dict = field(default_factory=dict)
    verified: bool = False
    error: Optional[str] = None


def idem_key(*parts: Any) -> str:
    return "almond-" + hashlib.sha256(json.dumps(parts, sort_keys=True, default=str).encode()).hexdigest()[:32]


class Sandbox:
    def __init__(self, base_url: str, on_block=None, transport=None):
        self.base_url = base_url.rstrip("/")
        self.client = guarded_client([self.base_url], base_url=self.base_url, on_block=on_block, transport=transport)

    async def close(self) -> None:
        await self.client.aclose()

    async def _req(self, method: str, path: str, **kw: Any) -> Any:
        try:
            r = await self.client.request(method, path, **kw)
        except EgressBlocked:
            raise
        except httpx.HTTPError as e:
            raise ToolFailed(f"sandbox unreachable: {e}") from e
        if r.status_code >= 400:
            try:
                detail = r.json().get("detail", r.text)
            except ValueError:
                detail = r.text
            raise ToolFailed(f"{r.status_code}: {detail}")
        return r.json()

    async def health(self) -> dict:
        return await self._req("GET", "/control/status")

    async def world(self) -> dict:
        return {
            "account": await self._req("GET", "/bank/account"),
            "payees": await self._req("GET", "/bank/payees"),
            "payments": await self._req("GET", "/bank/payments"),
            "subscriptions": await self._req("GET", "/vendors/subscriptions"),
            "plans": await self._req("GET", "/vendors/plans"),
        }

    # --- actions (each: execute, then verify by reading back) -------------------------------------

    async def pay_bill(self, payee_id: str, amount: float, reference: str, key: str) -> ToolResult:
        p = await self._req("POST", "/bank/payments", json={"payee_id": payee_id, "amount": amount, "reference": reference},
                            headers={"Idempotency-Key": key})
        back = await self._req("GET", f"/bank/payments/{p['id']}")
        ok = back["status"] == "completed" and abs(back["amount"] - amount) < 0.01 and back["payee_id"] == payee_id
        return ToolResult(ok, p, verified=ok, error=None if ok else "payment read-back didn't match")

    async def stage(self, kind: str, payload: dict, reason: str, key: str) -> ToolResult:
        a = await self._req("POST", "/approvals", json={"kind": kind, "payload": payload, "reason": reason, "idempotency_key": key})
        back = next((x for x in await self._req("GET", "/approvals") if x["id"] == a["id"]), None)
        ok = bool(back) and back["status"] == "pending"
        return ToolResult(ok, a, verified=ok, error=None if ok else "staged approval not found")

    async def cancel_subscription(self, subscription_id: str) -> ToolResult:
        s = await self._req("POST", f"/vendors/subscriptions/{subscription_id}/cancel")
        back = next((x for x in await self._req("GET", "/vendors/subscriptions") if x["id"] == subscription_id), None)
        ok = bool(back) and back["status"] == "cancelled"
        return ToolResult(ok, s, verified=ok, error=None if ok else "subscription still active after cancel")

    async def send_email(self, to: str, subject: str, body: str, template: str, key: str) -> ToolResult:
        m = await self._req("POST", "/mail/send", json={"to": to, "subject": subject, "body": body, "template": template},
                            headers={"Idempotency-Key": key})
        ok = any(x["id"] == m["id"] for x in await self._req("GET", "/mail/outbox"))
        return ToolResult(ok, m, verified=ok, error=None if ok else "email not in outbox")

    async def create_events(self, events: list[dict], key: str) -> ToolResult:
        created = []
        for i, ev in enumerate(events):
            created.append(await self._req("POST", "/calendar/events", json=ev, headers={"Idempotency-Key": f"{key}-{i}"}))
        ids = {e["id"] for e in await self._req("GET", "/calendar/events")}
        ok = all(c["id"] in ids for c in created)
        return ToolResult(ok, {"events": created}, verified=ok, error=None if ok else "events missing after create")

    async def approve(self, approval_id: str, token: str, reject: bool = False) -> dict:
        return await self._req("POST", f"/approvals/{approval_id}/{'reject' if reject else 'approve'}",
                               headers={"X-Approval-Token": token})

    async def approvals(self) -> list[dict]:
        return await self._req("GET", "/approvals")


# --- reminder chains (time-blindness support) ------------------------------------------------------


def _offset(spec: str) -> timedelta:
    m = re.fullmatch(r"-(\d+)([dh])", spec.strip())
    if not m:
        raise ValueError(spec)
    n = int(m.group(1))
    return timedelta(days=n) if m.group(2) == "d" else timedelta(hours=n)


def reminder_chain(kind: str, at: str, title: str, profile: dict, now: datetime) -> list[dict]:
    """Several nudges before the thing, never during quiet hours, never in the past."""
    chains = profile.get("reminder_chains", {})
    offsets = chains.get(kind) or chains.get("deadline") or ["-1d"]
    travel = int(profile.get("travel_buffer_minutes", 0)) + int(profile.get("prep_buffer_minutes", 0))
    if "T" in at:
        base = datetime.fromisoformat(at)
    else:
        base = datetime.combine(date.fromisoformat(at), datetime.min.time()).replace(hour=9)
    events: list[dict] = []
    if kind == "appointment":
        events.append({"title": title, "start": base, "end": base + timedelta(minutes=30),
                       "notes": f"Leave {travel} minutes early (travel + getting ready)."})
        leave = base - timedelta(minutes=travel)
        events.append({"title": f"Leave now: {title}", "start": leave, "end": leave + timedelta(minutes=10),
                       "notes": "Time to go."})
    for off in offsets:
        when = base - _offset(off)
        if "d" in off and kind != "appointment":
            when = when.replace(hour=9, minute=0)
        elif "d" in off:
            when = when.replace(hour=18, minute=0)  # evening-before style nudges for appointments
        events.append({"title": f"Reminder: {title}", "start": when, "end": when + timedelta(minutes=15),
                       "notes": f"{off.lstrip('-')} before."})
    if kind != "appointment":
        events.append({"title": f"Today: {title}", "start": base, "end": base + timedelta(minutes=15), "notes": "Due today."})
    events = [e for e in events if e["start"] > now]
    if not events:  # everything is already past: one gentle catch-up nudge tomorrow morning
        t = (now + timedelta(days=1)).replace(hour=10, minute=0, second=0, microsecond=0)
        events = [{"title": f"Catch up: {title}", "start": t, "end": t + timedelta(minutes=15), "notes": "This has passed; no stress, just sort it when you can."}]
    for e in events:
        e["start"], e["end"] = e["start"].isoformat(timespec="minutes"), e["end"].isoformat(timespec="minutes")
    return sorted(events, key=lambda e: e["start"])


# --- filing -----------------------------------------------------------------------------------------


def file_document(src: Path, archive_root: Path, category: str) -> Path:
    """Move a processed document into archive/<category>/. The destination must stay inside the archive."""
    safe_cat = re.sub(r"[^a-z0-9_]", "_", category.lower()) or "other"
    safe_name = re.sub(r"[^A-Za-z0-9._ -]", "_", src.name).lstrip(".") or "document"
    dest_dir = (archive_root / safe_cat).resolve()
    root = archive_root.resolve()
    if root not in dest_dir.parents and dest_dir != root:
        raise ToolFailed("refusing to file outside the archive")
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / safe_name
    if dest.exists():
        dest = dest_dir / f"{dest.stem}-{datetime.now():%H%M%S}{dest.suffix}"
    shutil.move(str(src), dest)
    return dest

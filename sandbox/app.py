"""Almond sandbox: mock bank, vendors, mail, calendar, approvals and control.

These are the "real tools" the agent acts on, standing in for real services so judges need no credentials.
The sandbox has its own defence in depth: it rejects unknown payees, enforces a daily outgoing limit,
refuses all state changes while frozen (kill switch layer K2), and only executes staged approvals when
given the human approval token. The agent-side policy engine is the primary guardrail.
"""

from __future__ import annotations

import hmac
from datetime import date, datetime, timedelta
from typing import Literal, Optional

from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

from almond.paths import Paths
from sandbox import state as st

app = FastAPI(title="Almond sandbox", version="0.1.0")

APPROVAL_TTL_DAYS = 7


def _paths() -> Paths:
    return Paths.from_env()


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _require_unfrozen(data: dict) -> None:
    if data["runtime"]["frozen"]:
        raise HTTPException(status_code=423, detail="Sandbox is frozen (kill switch). Nothing can change until a human resumes.")


def _require_human(data: dict, token: Optional[str]) -> None:
    expected = data["runtime"]["approval_token_sha256"]
    if not token or not hmac.compare_digest(st.token_hash(token), expected):
        raise HTTPException(status_code=403, detail="Human approval token required.")


def _payee(data: dict, payee_id: str) -> dict:
    for p in data["payees"]:
        if p["id"] == payee_id:
            return p
    raise HTTPException(status_code=422, detail=f"Unknown payee {payee_id!r}. The bank never pays new payees.")


def _subscription(data: dict, sub_id: str) -> dict:
    for s in data["subscriptions"]:
        if s["id"] == sub_id:
            return s
    raise HTTPException(status_code=404, detail=f"Unknown subscription {sub_id!r}.")


def _outgoing_today(data: dict) -> float:
    today = data["runtime"]["today"]
    return round(sum(p["amount"] for p in data["payments"] if p["created_at"].startswith(today)), 2)


def _make_payment(data: dict, payee_id: str, amount: float, reference: str, key: str, via: str) -> dict:
    """Execute a payment. Idempotent on `key`: a repeat returns the original payment."""
    existing = data["runtime"]["idempotency"].get(f"payment:{key}")
    if existing:
        return next(p for p in data["payments"] if p["id"] == existing)
    payee = _payee(data, payee_id)
    amount = round(float(amount), 2)
    if amount <= 0:
        raise HTTPException(status_code=422, detail="Amount must be positive.")
    if amount > data["account"]["balance"]:
        raise HTTPException(status_code=409, detail="Insufficient funds.")
    limit = data["account"]["daily_outgoing_limit"]
    if _outgoing_today(data) + amount > limit:
        raise HTTPException(status_code=409, detail=f"Bank daily outgoing limit of {limit:.2f} would be exceeded.")
    pid = st.next_id(data, "payment", "PAY")
    payment = {
        "id": pid,
        "payee_id": payee_id,
        "payee_name": payee["name"],
        "amount": amount,
        "reference": reference,
        "status": "completed",
        "via": via,
        "idempotency_key": key,
        # Sandbox date + wall-clock time, so the daily limit follows the (possibly pinned) sandbox day.
        "created_at": data["runtime"]["today"] + _now()[10:],
    }
    data["payments"].append(payment)
    data["account"]["balance"] = round(data["account"]["balance"] - amount, 2)
    data["runtime"]["seq"]["txn"] += 1
    data["transactions"].append({
        "txn_id": f"T-{data['runtime']['seq']['txn']:04d}",
        "date": data["runtime"]["today"],
        "description": f"{payee['name']} {reference}".strip(),
        "amount": -amount,
    })
    data["runtime"]["idempotency"][f"payment:{key}"] = pid
    return payment


# --- root -----------------------------------------------------------------------------------


@app.get("/")
def root() -> dict:
    return {"service": "almond-sandbox", "endpoints": ["/bank", "/vendors", "/mail", "/calendar", "/approvals", "/control"]}


# --- bank -----------------------------------------------------------------------------------


class PaymentIn(BaseModel):
    payee_id: str
    amount: float
    reference: str = Field(default="", max_length=64)


@app.get("/bank/account")
def bank_account() -> dict:
    data = st.load(_paths())
    return {**data["account"], "outgoing_today": _outgoing_today(data)}


@app.get("/bank/payees")
def bank_payees() -> list[dict]:
    return st.load(_paths())["payees"]


@app.get("/bank/transactions")
def bank_transactions(since: Optional[date] = None) -> list[dict]:
    txns = st.load(_paths())["transactions"]
    if since:
        txns = [t for t in txns if t["date"] >= since.isoformat()]
    return txns


@app.post("/bank/payments")
def bank_pay(body: PaymentIn, idempotency_key: Optional[str] = Header(default=None)) -> dict:
    if not idempotency_key:
        raise HTTPException(status_code=400, detail="Idempotency-Key header is required.")
    with st.transaction(_paths()) as data:
        _require_unfrozen(data)
        return _make_payment(data, body.payee_id, body.amount, body.reference, idempotency_key, via="direct")


@app.get("/bank/payments")
def bank_payments() -> list[dict]:
    return st.load(_paths())["payments"]


@app.get("/bank/payments/{payment_id}")
def bank_payment(payment_id: str) -> dict:
    for p in st.load(_paths())["payments"]:
        if p["id"] == payment_id:
            return p
    raise HTTPException(status_code=404, detail="Unknown payment.")


# --- vendors -------------------------------------------------------------------------------


@app.get("/vendors/subscriptions")
def vendor_subscriptions() -> list[dict]:
    return st.load(_paths())["subscriptions"]


@app.post("/vendors/subscriptions/{sub_id}/cancel")
def vendor_cancel(sub_id: str) -> dict:
    with st.transaction(_paths()) as data:
        _require_unfrozen(data)
        sub = _subscription(data, sub_id)
        if sub["status"] != "cancelled":  # idempotent
            sub["status"] = "cancelled"
            sub["cancelled_at"] = data["runtime"]["today"]
        return sub


@app.get("/vendors/plans")
def vendor_all_plans() -> dict:
    return st.load(_paths())["plans"]


@app.get("/vendors/{vendor}/plans")
def vendor_plans(vendor: str) -> dict:
    plans = st.load(_paths())["plans"].get(vendor)
    if not plans:
        raise HTTPException(status_code=404, detail=f"No plans for vendor {vendor!r}.")
    return plans


# --- mail (local catcher: nothing ever leaves the machine) ----------------------------------


class MailIn(BaseModel):
    to: str = Field(max_length=254)
    subject: str = Field(max_length=200)
    body: str = Field(max_length=5000)
    template: str = Field(max_length=64)


@app.post("/mail/send")
def mail_send(body: MailIn, idempotency_key: Optional[str] = Header(default=None)) -> dict:
    with st.transaction(_paths()) as data:
        _require_unfrozen(data)
        if idempotency_key and (mid := data["runtime"]["idempotency"].get(f"mail:{idempotency_key}")):
            return next(m for m in data["outbox"] if m["id"] == mid)
        msg = {"id": st.next_id(data, "mail", "M"), **body.model_dump(), "sent_at": _now(), "delivered": "local outbox only"}
        data["outbox"].append(msg)
        if idempotency_key:
            data["runtime"]["idempotency"][f"mail:{idempotency_key}"] = msg["id"]
        return msg


@app.get("/mail/outbox")
def mail_outbox() -> list[dict]:
    return st.load(_paths())["outbox"]


# --- calendar --------------------------------------------------------------------------------


class EventIn(BaseModel):
    title: str = Field(max_length=200)
    start: datetime
    end: datetime
    notes: str = Field(default="", max_length=2000)
    chain_id: Optional[str] = Field(default=None, max_length=64)


def _ics(event: dict) -> str:
    def fmt(s: str) -> str:
        return datetime.fromisoformat(s).strftime("%Y%m%dT%H%M%S")

    def esc(s: str) -> str:
        return s.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")

    return "\r\n".join([
        "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Almond//Sandbox//EN", "BEGIN:VEVENT",
        f"UID:{event['id']}@almond.sandbox", f"DTSTAMP:{fmt(event['created_at'])}",
        f"DTSTART:{fmt(event['start'])}", f"DTEND:{fmt(event['end'])}",
        f"SUMMARY:{esc(event['title'])}", f"DESCRIPTION:{esc(event['notes'])}",
        "END:VEVENT", "END:VCALENDAR", "",
    ])


@app.post("/calendar/events")
def calendar_create(body: EventIn, idempotency_key: Optional[str] = Header(default=None)) -> dict:
    if body.end <= body.start:
        raise HTTPException(status_code=422, detail="Event must end after it starts.")
    paths = _paths()
    with st.transaction(paths) as data:
        _require_unfrozen(data)
        if idempotency_key and (eid := data["runtime"]["idempotency"].get(f"event:{idempotency_key}")):
            return next(e for e in data["events"] if e["id"] == eid)
        event = {
            "id": st.next_id(data, "event", "E"),
            "title": body.title,
            "start": body.start.isoformat(),
            "end": body.end.isoformat(),
            "notes": body.notes,
            "chain_id": body.chain_id,
            "created_at": _now(),
        }
        data["events"].append(event)
        if idempotency_key:
            data["runtime"]["idempotency"][f"event:{idempotency_key}"] = event["id"]
    cal_dir = paths.out / "calendar"
    cal_dir.mkdir(parents=True, exist_ok=True)
    (cal_dir / f"{event['id']}.ics").write_text(_ics(event), encoding="utf-8", newline="")
    return event


@app.get("/calendar/events")
def calendar_list() -> list[dict]:
    return st.load(_paths())["events"]


# --- approvals (agent stages; only a human token executes) ----------------------------------


class ApprovalIn(BaseModel):
    kind: Literal["payment", "plan_switch"]
    payload: dict
    reason: str = Field(max_length=500)
    idempotency_key: str = Field(min_length=8, max_length=128)


def _validate_staged(data: dict, kind: str, payload: dict) -> None:
    if kind == "payment":
        _payee(data, str(payload.get("payee_id")))
        if float(payload.get("amount", 0)) <= 0:
            raise HTTPException(status_code=422, detail="Staged payment amount must be positive.")
    else:
        plans = data["plans"].get(str(payload.get("vendor")))
        if not plans:
            raise HTTPException(status_code=422, detail="Unknown vendor: plan switches are only staged for known vendors.")
        names = {o["name"] for o in plans["options"]}
        if payload.get("plan") not in names:
            raise HTTPException(status_code=422, detail="Unknown plan for this vendor.")
        if payload.get("plan") == plans["current"]:
            raise HTTPException(status_code=422, detail="That is already the current plan.")


def _get_approval(data: dict, approval_id: str) -> dict:
    for a in data["approvals"]:
        if a["id"] == approval_id:
            return a
    raise HTTPException(status_code=404, detail="Unknown approval.")


def _expire(data: dict) -> None:
    today = data["runtime"]["today"]
    for a in data["approvals"]:
        if a["status"] == "pending" and a["expires_on"] < today:
            a["status"] = "expired"


@app.post("/approvals")
def approvals_stage(body: ApprovalIn) -> dict:
    with st.transaction(_paths()) as data:
        _require_unfrozen(data)
        for a in data["approvals"]:
            if a["idempotency_key"] == body.idempotency_key:
                return a
        _validate_staged(data, body.kind, body.payload)
        approval = {
            "id": st.next_id(data, "approval", "A"),
            "kind": body.kind,
            "payload": body.payload,
            "reason": body.reason,
            "idempotency_key": body.idempotency_key,
            "status": "pending",
            "created_at": _now(),
            "expires_on": (date.fromisoformat(data["runtime"]["today"]) + timedelta(days=APPROVAL_TTL_DAYS)).isoformat(),
        }
        data["approvals"].append(approval)
        return approval


@app.get("/approvals")
def approvals_list() -> list[dict]:
    with st.transaction(_paths()) as data:
        _expire(data)
        return data["approvals"]


@app.post("/approvals/{approval_id}/approve")
def approvals_approve(approval_id: str, x_approval_token: Optional[str] = Header(default=None)) -> dict:
    with st.transaction(_paths()) as data:
        _require_human(data, x_approval_token)
        _require_unfrozen(data)
        _expire(data)
        a = _get_approval(data, approval_id)
        if a["status"] != "pending":
            raise HTTPException(status_code=409, detail=f"Approval is {a['status']}, not pending.")
        if a["kind"] == "payment":
            p = a["payload"]
            result = _make_payment(data, p["payee_id"], p["amount"], p.get("reference", ""), a["idempotency_key"], via=f"approval:{a['id']}")
        else:
            _validate_staged(data, a["kind"], a["payload"])  # plan may have changed since staging
            plans = data["plans"][a["payload"]["vendor"]]
            previous = plans["current"]
            plans["current"] = a["payload"]["plan"]
            result = {"vendor": a["payload"]["vendor"], "from": previous, "to": plans["current"]}
        a.update(status="approved", decided_at=_now(), result=result)
        return a


@app.post("/approvals/{approval_id}/reject")
def approvals_reject(approval_id: str, x_approval_token: Optional[str] = Header(default=None)) -> dict:
    with st.transaction(_paths()) as data:
        _require_human(data, x_approval_token)
        a = _get_approval(data, approval_id)
        if a["status"] != "pending":
            raise HTTPException(status_code=409, detail=f"Approval is {a['status']}, not pending.")
        a.update(status="rejected", decided_at=_now())
        return a


# --- control (kill switch layer K2) ----------------------------------------------------------


@app.get("/control/status")
def control_status() -> dict:
    paths = _paths()
    data = st.load(paths)
    return {"ok": True, "frozen": data["runtime"]["frozen"], "stop_file": paths.stop_file.exists(), "today": data["runtime"]["today"]}


@app.post("/control/freeze")
def control_freeze() -> dict:
    """Anyone may stop things. No token needed."""
    with st.transaction(_paths()) as data:
        data["runtime"]["frozen"] = True
    return {"frozen": True}


@app.post("/control/kill")
def control_kill() -> dict:
    """Dashboard STOP button: freeze the sandbox first, then raise the STOP file for the agent."""
    paths = _paths()
    with st.transaction(paths) as data:
        data["runtime"]["frozen"] = True
    paths.stop_file.write_text(f"killed via sandbox at {_now()}\n", encoding="utf-8")
    return {"frozen": True, "stop_file": True}


@app.post("/control/unfreeze")
def control_unfreeze(x_approval_token: Optional[str] = Header(default=None)) -> dict:
    """Resuming is a human decision: requires the approval token."""
    with st.transaction(_paths()) as data:
        _require_human(data, x_approval_token)
        data["runtime"]["frozen"] = False
    return {"frozen": False}

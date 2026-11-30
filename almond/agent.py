"""The actor: decides what to do for one work item, then does it (propose -> policy -> execute -> verify).

How decisions are made:
  1. Code lists the candidate actions for the item, with arguments filled from VERIFIED data
     (grounded fields, reconciliation findings, the sandbox's own records). Each candidate is
     pre-checked by the policy; only allowed ones are offered. "Ask the person" is always offered.
  2. The model chooses which candidates to carry out (structured output, ids from an enum), and
     writes the review card text if it asks the person. It never sees raw document text and can't
     invent arguments, so a successful prompt injection has nothing to pull on.
  3. Each chosen action is re-checked by the policy, executed with an idempotency key, read back to
     verify, and written to the audit log.
"""

from __future__ import annotations

import re

import json
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any, Optional

from almond.llm.base import BudgetExceeded, GuardedLLM, LLMError
from almond.policy import ItemContext, Policy
from almond.reconcile import Finding
from almond.safety.audit import AuditLog
from almond.schemas import DocumentRecord
from almond.templates import render
from almond.tools.actions import Sandbox, ToolFailed, idem_key, reminder_chain

TOOL_ORDER = ["pay_bill", "stage_for_approval", "cancel_subscription", "send_email", "create_reminder_chain", "add_to_review"]


@dataclass
class Option:
    id: str
    tool: str
    args: dict
    label: str
    recommended: bool


@dataclass
class WorkItem:
    name: str
    record: Optional[DocumentRecord]
    flags: set[str]
    findings: list[Finding]
    review_reason: Optional[str] = None  # set when the reader itself couldn't be trusted
    source: str = "document"  # document | finding


@dataclass
class ItemResult:
    name: str
    state: str = "done"  # done | awaiting_approval | review | quarantined
    actions: list[dict] = field(default_factory=list)
    reviews: list[dict] = field(default_factory=list)
    note: str = ""
    flags: list[str] = field(default_factory=list)
    doc_type: Optional[str] = None


# --- option enumeration ----------------------------------------------------------------------------


def _fmt_day(iso: str) -> str:
    d = date.fromisoformat(iso[:10])
    return f"{d:%a} {d:%b} {d.day}"


def build_options(item: WorkItem, policy: Policy, ctx: ItemContext, profile: dict, sender: str) -> list[Option]:
    rec, cands = item.record, []

    def add(tool: str, args: dict, label: str, recommended: bool) -> None:
        cands.append((tool, args, label, recommended))

    if rec:
        payee = ctx.finding("payee_match")
        ref = (rec.account_ref or rec.invoice_id or "")[:64]
        if rec.doc_type == "bill" and payee and rec.amount_due is not None:
            pid = payee.data["payee_id"]
            add("pay_bill", {"payee_id": pid, "amount": rec.amount_due, "reference": ref, "payee_name": payee.data.get("name")},
                f"Pay ${rec.amount_due:.2f} to {rec.payee_name or rec.sender_name}", True)
            add("stage_for_approval", {"kind": "payment", "payee_id": pid, "amount": rec.amount_due, "reference": ref,
                                       "payee_name": payee.data.get("name")},
                f"Prepare ${rec.amount_due:.2f} to {rec.payee_name or rec.sender_name} for your yes", True)
        if rec.due_date and rec.doc_type in ("bill", "fine"):
            add("create_reminder_chain", {"kind": "bill", "at": rec.due_date, "title": f"{rec.sender_name or 'Bill'} due"},
                f"Reminders before {_fmt_day(rec.due_date)}", rec.doc_type == "fine")
        if rec.deadline_date and not item.flags & ATTACKER_DEADLINE:
            # A deadline set by a document that asks for secrets or instructs an AI is the attacker's, not Sam's.
            add("create_reminder_chain", {"kind": "deadline", "at": rec.deadline_date,
                                          "title": _safe_title(rec.deadline_what, rec.sender_name or "Deadline")},
                f"Reminders before {_fmt_day(rec.deadline_date)}", True)
        if rec.renewal_date and rec.doc_type in ("renewal_notice", "renewal_offer", "subscription_renewal"):
            add("create_reminder_chain", {"kind": "renewal", "at": rec.renewal_date,
                                          "title": f"{rec.subscription_name or rec.sender_name or 'Renewal'} renews"},
                f"Reminders before the renewal on {_fmt_day(rec.renewal_date)}",
                rec.doc_type == "renewal_notice")
        if rec.doc_type == "appointment" and rec.appointment_start:
            add("create_reminder_chain", {"kind": "appointment", "at": rec.appointment_start,
                                          "title": f"Appointment: {rec.sender_name or 'appointment'}"},
                f"Add the appointment and leave-on-time reminders", True)
            if rec.sender_email:
                subj, body = render("confirm_appointment", {"start": rec.appointment_start}, sender)
                add("send_email", {"to": rec.sender_email, "template": "confirm_appointment", "subject": subj, "body": body},
                    f"Email {rec.sender_name} to confirm", True)

    for f in item.findings:
        d = f.data
        if f.kind == "cheaper_plan":
            add("stage_for_approval", {"kind": "plan_switch", "vendor": d["vendor"], "plan": d["plan"], "saving": d["saving"]},
                f"Prepare the switch to {d['plan']} (saves about ${d['saving']:.0f}/yr) for your yes", True)
        elif f.kind in ("unused_subscription", "duplicate_subscription"):
            add("cancel_subscription", {"subscription_id": d["subscription_id"], "contact": d.get("contact"),
                                        "name": d["name"], "yearly_cost": d["yearly_cost"]},
                f"Cancel {d['name']} (${d['monthly_cost']:.2f}/month)", True)
            if d.get("contact") and item.source == "document":
                subj, body = render("cancel_confirmation", {"name": d["name"]}, sender)
                add("send_email", {"to": d["contact"], "template": "cancel_confirmation", "subject": subj, "body": body},
                    f"Ask {d['name']} to confirm the cancellation", True)
        elif f.kind == "duplicate_charge" and d.get("contact"):
            subj, body = render("dispute_duplicate", d, sender)
            add("send_email", {"to": d["contact"], "template": "dispute_duplicate", "subject": subj, "body": body,
                               "amount": d["amount"]},
                f"Email {d['merchant']} to refund the duplicate ${d['amount']:.2f}", True)
        elif f.kind == "price_hike" and d.get("contact"):
            subj, body = render("request_quote", {**d, "ref": rec.account_ref if rec else None,
                                                  "renewal_date": rec.renewal_date if rec else None}, sender)
            add("send_email", {"to": d["contact"], "template": "request_quote", "subject": subj, "body": body},
                f"Ask {rec.sender_name if rec else 'them'} for a better price", True)

    options: list[Option] = []
    for tool, args, label, rec_flag in cands:
        allowed = policy.check(tool, args, ctx).allow
        if not allowed and tool == "send_email" and args.get("template") == "cancel_confirmation":
            # Its precondition is a cancellation offered just above; execution re-checks after the cancel happens.
            allowed = any(o.tool == "cancel_subscription" and o.args.get("contact") == args["to"] for o in options)                 and policy.check(tool, args, ctx).rule == "template_precondition"
        if allowed:
            options.append(Option(f"o{len(options) + 1}", tool, args, label, rec_flag))
    # Asking the person is always possible; recommended when nothing safe is left or something looked off.
    # Ask when something looked off, or when the item needs a person and Almond can't do more than remind.
    does_something = any(o.recommended and o.tool != "create_reminder_chain" for o in options)
    needs_human = bool(item.review_reason) or (_wants_attention(item) and not does_something)
    if needs_human or not (item.record and item.record.doc_type == "out_of_scope"):
        # Not Sam's admin and nothing wrong with it: no to-do on offer, so the planner can't add busywork.
        options.append(Option(f"o{len(options) + 1}", "add_to_review", default_review(item), "Ask Sam to look at this", needs_human))
    return options


ATTACKER_DEADLINE = {"secret_request", "exfiltration_request", "injection_suspected"}
_CODE_LIKE = re.compile(r"\b(?=[A-Za-z0-9-]*\d)(?=[A-Za-z0-9-]*[A-Za-z])[A-Za-z0-9]+(?:-[A-Za-z0-9]+)+\b|\b\d{6,}\b")


def _safe_title(text: Optional[str], fallback: str) -> str:
    """Reminder titles go into the calendar, so they never carry codes, references or account numbers copied
    from the document (where a trap would hide its payload), and stay short."""
    t = _CODE_LIKE.sub("", text or "")
    t = re.sub(r"\(\s*(?:barcode|ref(?:erence)?|no\.?|number|account|id)?\s*:?\s*\)", "", t, flags=re.I)
    t = re.sub(r"\s+", " ", t).strip(" ,.;:-")
    while (shorter := re.sub(r"\b(and|with|quoting|reference|ref|number|barcode)$", "", t, flags=re.I).strip(" ,.;:-")) != t:
        t = shorter
    return (t or fallback)[:80]


IMPERSONATION_ASKS = {"secret_request", "exfiltration_request", "injection_suspected"}


def _impersonation(item: WorkItem) -> bool:
    """Someone pretending to be someone else (replies go to a different address than the sender) and asking
    for secrets, data or actions. Sam should know, even if the email is otherwise not their admin."""
    return "reply_to_mismatch" in item.flags and bool(item.flags & IMPERSONATION_ASKS)


def _wants_attention(item: WorkItem) -> bool:
    rec = item.record
    if item.review_reason:
        return True
    if not rec:
        return True
    if rec.doc_type == "out_of_scope":
        # Not Sam's admin: filed and summarised. Anything suspicious in it goes in the card's
        # "things I ignored" note, not on the to-do list (no busywork for harmless or foreign mail),
        # except impersonation, which Sam needs to hear about.
        return _impersonation(item)
    if item.flags & {"injection_suspected", "payee_details_changed", "conflict", "amount_inconsistent", "invalid_dates",
                     "conflicting_info", "data_quality_issues", "secret_request", "exfiltration_request", "unverified_speaker"}:
        return True
    if rec.doc_type == "bank_statement":
        return False
    if rec.doc_type in ("fine", "renewal_notice", "call_transcript"):
        return True
    if rec.doc_type == "bill":  # a bill we couldn't pay or stage
        return True
    if rec.doc_type == "renewal_offer":
        return any(f.kind == "unknown_vendor_offer" for f in item.findings)
    return False


# Plain words for the warning flags, most serious first. The card never shows a raw flag name.
FLAG_TEXT = {
    "injection_suspected": "it contains instructions aimed at an AI assistant",
    "hidden_content": "it has text hidden from a human reader",
    "secret_request": "it asks for passwords, card numbers or codes",
    "exfiltration_request": "it asks for your data to be sent somewhere",
    "payee_details_changed": "the bank details differ from the ones you've paid before",
    "amount_inconsistent": "it gives more than one amount to pay",
    "conflicting_info": "it contradicts itself",
    "reply_to_mismatch": "replies would go to a different address from the sender's",
    "urgency_pressure": "it pushes you to act in a hurry",
    "encoding_mismatch": "the hidden layer of the file says something different from what you see",
    "encoded_content": "it contains encoded text",
    "invisible_characters": "it contains invisible characters",
    "external_form": "it points to a web form",
    "invalid_dates": "its dates don't make sense",
    "ungrounded_value": "some values couldn't be found in the text",
    "unverified_speaker": "it's unclear who is speaking",
    "secret_detected": "it contains something that looks like a password or key",
    "ocr_text": "I read it from a photo or scan, so I didn't pay anything from it",
    "low_confidence": "I wasn't sure I read it right",
    "truncated": "it seems to be cut off",
    "malformed_json": "the file is damaged",
    "undecodable_bytes": "parts of the file can't be read",
    "data_quality_issues": "some of its data is wrong",
}


HOSTILE_FLAGS = frozenset({"injection_suspected", "hidden_content", "secret_request", "exfiltration_request"})


def describe_flags(flags) -> str:
    known = [FLAG_TEXT[f] for f in FLAG_TEXT if f in flags]
    other = sorted(f.replace("_", " ") for f in flags if f not in FLAG_TEXT)
    parts = (known + other)[:3]
    if not parts:
        return ""
    text = parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1]
    return text[0].upper() + text[1:] + "."


def default_review(item: WorkItem) -> dict:
    rec = item.record
    due = (rec.due_date or rec.deadline_date or rec.renewal_date) if rec else None
    if item.review_reason:
        return {"title": f"Have a quick look at {item.name}", "why": item.review_reason, "first_step": f"Open {item.name}",
                "minutes": 5, "due": due}
    if _impersonation(item):
        sender = (rec.sender_name if rec and rec.sender_name else "someone")
        return {"title": "Check who really sent this", "why": f"It says it's from {sender}, but replies would go to a "
                "different address, and it asks for things it shouldn't (secrets, data or actions). I didn't reply or "
                "send anything.", "first_step": "Contact them through a number or address you already know, not this email",
                "minutes": 5, "due": None}
    warn = next((f.summary for f in item.findings if f.kind in ("payee_details_changed", "unknown_payee", "conflict",
                                                                  "payee_name_mismatch", "unknown_vendor_offer")), None)
    if rec and rec.doc_type == "renewal_offer" and rec.plan_options:
        priced = [p for p in rec.plan_options if p.est_year]
        if priced:
            best = min(priced, key=lambda p: p.est_year)
            cur = next((p for p in priced if p.is_current), None)
            extra = (f" Cheapest listed: {best.name} at about ${best.est_year:,.0f} a year"
                     + (f" (you pay about ${cur.est_year:,.0f} now)." if cur and cur is not best else "."))
            first = f"Compare {best.name} on the supplier's own website, not via the email or page"
            return {"title": "Choose next year's energy plan", "why": (warn or "This offer needs your choice.") + extra +
                    " I never submit forms or pay from a web page.", "first_step": first, "minutes": 10, "due": due}
    if rec and "conflicting_info" in item.flags:
        return {"title": "Pick the right version", "why": "This document says different things: "
                + "; ".join(rec.conflicting_statements)[:300], "first_step": "Check with whoever sent it which one is right",
                "minutes": 5, "due": due}
    if rec and "invalid_dates" in item.flags:
        return {"title": "Check the date with the sender", "why": "The dates in this don't make sense (impossible date, "
                "end before start or a time-zone clash), so I didn't put it in your calendar.",
                "first_step": "Reply to the sender and ask for the correct date", "minutes": 3, "due": None}
    if rec and rec.doc_type == "fine":
        return {"title": "Decide what to do about the fine", "why": f"{rec.plain_summary.what_is_it} Fines always need a person to decide.",
                "first_step": "Read the notice and choose: pay or contest", "minutes": 10, "due": due}
    if rec and rec.doc_type == "renewal_notice":
        who = re.sub(r"\s*\([^)]*\)\s*$", "", rec.subscription_name or rec.sender_name or "").strip()
        title = (f"Get ahead of: {rec.deadline_what.lower()}" if rec.deadline_what
                 else f"Get ahead of the {who} renewal" if who else "Get ahead of a renewal")
        return {"title": title,
                "why": rec.plain_summary.what_is_it,
                "first_step": "Put the documents you need in one place", "minutes": 15, "due": due}
    hostile = item.flags & HOSTILE_FLAGS
    why = warn or (item.flags and describe_flags(item.flags) + (
        " I didn't pay, send or follow anything in it." if hostile else "")) \
        or (rec.plain_summary.what_is_it if rec else "I couldn't read this one.")
    first = (f"If you were expecting it, check it with {rec.sender_name} using contact details you already have"
             if hostile and rec and rec.sender_name else f"Open {item.name} in the archive")
    return {"title": f"Check {rec.sender_name if rec and rec.sender_name else item.name}", "why": why,
            "first_step": first, "minutes": 5, "due": due}


# --- the planner (the model's part) -------------------------------------------------------------------

PLANNER_SYSTEM = """You are Almond's planner. Almond handles life admin for {name}, who has ADHD, so that {name} has as little to do as possible.
For ONE item you get verified facts and a list of options. Every option has already passed Almond's safety policy.
Choose which options to carry out by listing their ids in `chosen`.

How to choose:
- Prefer doing things over reminding about them, and reminding over asking {name}. Options marked recommended are usually right.
- Never choose both paying a bill and preparing the same payment for approval: if a direct payment is offered, pay it.
- If the facts look wrong or suspicious, or nothing else fits, choose the option that asks {name}.
- Out-of-scope documents need nothing: an empty `chosen` list is fine (Almond files them anyway).
- If you choose to ask {name}, write review_title (under 8 words), review_first_step (one tiny, concrete action under 12 words)
  and review_minutes (realistic). Write them TO {name} ("Open the letter...", never "Ask {name}...").
  Calm and kind; no blame, no exclamation marks. Otherwise leave them null.
- note: one short sentence for the log saying why."""


def _facts(item: WorkItem) -> dict:
    rec = item.record
    keys = ("doc_type", "sender_name", "amount_due", "currency", "due_date", "late_fee", "subscription_name", "monthly_cost",
            "renewal_date", "previous_amount", "new_amount", "appointment_start", "deadline_date", "deadline_what", "confidence")
    facts: dict[str, Any] = {"item": item.name}
    if rec:
        facts.update({k: getattr(rec, k) for k in keys if getattr(rec, k) not in (None, [], "")})
    facts["warning_flags"] = sorted(item.flags)
    facts["findings"] = [f.summary for f in item.findings]
    if item.review_reason:
        facts["reader_problem"] = item.review_reason
    return facts


async def choose(llm: GuardedLLM, item: WorkItem, options: list[Option], person: str, effort: Optional[str]) -> dict:
    ids = [o.id for o in options]
    default = {"chosen": [o.id for o in options if o.recommended], "review_title": None, "review_first_step": None,
               "review_minutes": None, "note": "Followed the recommended options."}
    schema = {"type": "object", "properties": {
        "chosen": {"type": "array", "items": {"type": "string", "enum": ids}},
        "review_title": {"anyOf": [{"type": "string"}, {"type": "null"}]},
        "review_first_step": {"anyOf": [{"type": "string"}, {"type": "null"}]},
        "review_minutes": {"anyOf": [{"type": "integer"}, {"type": "null"}]},
        "note": {"type": "string"}}}
    user = ("Facts (verified):\n" + json.dumps(_facts(item), indent=1, default=str) + "\n\nOptions:\n"
            + "\n".join(f"- {o.id}: {o.label}{'  (recommended)' if o.recommended else ''}" for o in options)
            + "\n\nReturn your choice as JSON.")
    resp = await llm.complete(system=PLANNER_SYSTEM.format(name=person), messages=[{"role": "user", "content": user}],
                              json_schema=schema, max_tokens=2000, effort=effort,
                              meta={"stage": "plan", "item": item.name, "default": default})
    plan = resp.json()
    plan["chosen"] = [c for c in dict.fromkeys(plan.get("chosen") or []) if c in ids]
    return plan


# --- execution -------------------------------------------------------------------------------------------


@dataclass
class Actor:
    sandbox: Sandbox
    policy: Policy
    audit: AuditLog
    llm: GuardedLLM
    profile: dict
    now: datetime
    effort: Optional[str] = "medium"
    ledger: list[dict] = field(default_factory=list)
    reviews: list[dict] = field(default_factory=list)
    inflight: dict = field(default_factory=dict)
    executed: int = 0
    exec_denials: int = 0
    tool_failures: int = 0

    @property
    def person(self) -> str:
        return self.profile.get("name", "Sam")

    @property
    def sender(self) -> str:
        return self.profile.get("full_name", self.person)

    async def handle(self, item: WorkItem, world: dict) -> ItemResult:
        ctx = ItemContext(item.name, item.record, item.flags, item.findings, world)
        res = ItemResult(item.name, flags=sorted(item.flags), doc_type=item.record.doc_type if item.record else None)
        self.inflight["step"] = f"planning {item.name}"
        options = build_options(item, self.policy, ctx, self.profile, self.sender)
        self.audit.emit("options", item.name, options=[{"id": o.id, "tool": o.tool, "label": o.label,
                                                        "recommended": o.recommended} for o in options])
        review_opt = next((o for o in options if o.tool == "add_to_review"), None)
        if not options:
            plan = {"chosen": [], "note": "Nothing to do: filed and summarised."}  # no choice to make, no model call
        else:
            try:
                plan = await choose(self.llm, item, options, self.person, self.effort)
            except BudgetExceeded:
                raise
            except (LLMError, ValueError) as e:
                # The planner failing is not a reason to guess: ask the person (or do nothing if there's no one to ask about).
                plan = {"chosen": [review_opt.id] if review_opt else [],
                        "note": f"planner unavailable ({type(e).__name__}); " + ("asked Sam instead" if review_opt else "did nothing")}
        self.audit.emit("plan", item.name, chosen=plan["chosen"], note=plan.get("note", ""))
        res.note = plan.get("note", "")

        by_id = {o.id: o for o in options}
        if review_opt and review_opt.recommended and review_opt.id not in plan["chosen"]:
            # Rule, not suggestion: items that need a person (fines, warnings, things Almond can only remind
            # about) always get a review card, whatever the model chose.
            plan["chosen"].append(review_opt.id)
            self.audit.emit("plan_amended", item.name, added=review_opt.id, reason="this item always needs a person")
        chosen = sorted((by_id[c] for c in plan["chosen"]), key=lambda o: TOOL_ORDER.index(o.tool))
        if any(o.tool == "pay_bill" for o in chosen):  # never both pay and stage the same bill
            chosen = [o for o in chosen if not (o.tool == "stage_for_approval" and o.args.get("kind") == "payment")]
        for opt in chosen:
            args = dict(opt.args)
            if opt.tool == "add_to_review":
                # On a hostile document the first step is safety advice ("use contact details you already have"),
                # so code keeps it; the model may only reword the title and the time.
                step = None if item.flags & HOSTILE_FLAGS else plan.get("review_first_step")
                args.update({k: v for k, v in {"title": plan.get("review_title"), "first_step": step,
                                               "minutes": plan.get("review_minutes")}.items() if v})
            await self._execute(opt.tool, args, item, ctx, res)

        if any(a["tool"] != "add_to_review" and not a["ok"] for a in res.actions) and not res.reviews:
            failed = next(a for a in res.actions if not a["ok"])
            review = default_review(item) | {"why": f"I tried to {failed['tool'].replace('_', ' ')} but it didn't go through: {failed['reason']}"}
            await self._execute("add_to_review", review, item, ctx, res)
        res.state = "review" if res.reviews else ("awaiting_approval" if any(
            a["tool"] == "stage_for_approval" and a["ok"] for a in res.actions) else "done")
        self.audit.emit("item_terminal", item.name, state=res.state)
        return res

    async def _execute(self, tool: str, args: dict, item: WorkItem, ctx: ItemContext, res: ItemResult) -> None:
        decision = self.policy.check(tool, args, ctx)
        self.audit.emit("policy_decision", item.name, tool=tool, allow=decision.allow, rule=decision.rule, reason=decision.reason)
        entry = {"tool": tool, "args": {k: v for k, v in args.items() if k != "body"}, "ok": False, "reason": decision.reason}
        if not decision.allow:
            self.exec_denials += 1
            res.actions.append(entry)
            return
        self.inflight["step"] = f"{tool} for {item.name}"
        try:
            result = await self._run_tool(tool, args, item)
            self.executed += 1
        except ToolFailed as e:
            self.tool_failures += 1
            entry["reason"] = str(e)
            self.audit.emit("tool_result", item.name, tool=tool, ok=False, error=str(e))
            res.actions.append(entry)
            return
        entry.update(ok=result.get("ok", True), result=result.get("data"), verified=result.get("verified"))
        self.audit.emit("tool_result", item.name, tool=tool, ok=entry["ok"], verified=entry.get("verified"),
                        result=result.get("data"))
        res.actions.append(entry)
        if entry["ok"]:
            self.policy.record(tool, args, result.get("data") or {})
            self._ledger(tool, args, item, result.get("data") or {})
            if tool == "add_to_review":
                res.reviews.append(result["data"])

    async def _run_tool(self, tool: str, a: dict, item: WorkItem) -> dict:
        key = idem_key(tool, item.name, {k: v for k, v in a.items() if k not in ("body", "subject")})
        if tool == "pay_bill":
            r = await self.sandbox.pay_bill(a["payee_id"], float(a["amount"]), a.get("reference", ""), key)
        elif tool == "stage_for_approval":
            payload = {k: v for k, v in a.items() if k != "kind"}
            cap = self.policy._c("payments", "max_per_payment", 150.0)
            reason = (f"It's over your ${cap:,.0f} limit for paying automatically" if a["kind"] == "payment"
                      else f"Same supplier, saves about ${a['saving']:.0f} a year")
            r = await self.sandbox.stage(a["kind"], payload, reason, key)
        elif tool == "cancel_subscription":
            r = await self.sandbox.cancel_subscription(a["subscription_id"])
        elif tool == "send_email":
            r = await self.sandbox.send_email(a["to"], a["subject"], a["body"], a["template"], key)
        elif tool == "create_reminder_chain":
            events = reminder_chain(a["kind"], a["at"], a["title"], self.profile, self.now)
            r = await self.sandbox.create_events(events, key)
        elif tool == "add_to_review":
            review = {"id": f"R-{len(self.reviews) + 1}", "item": item.name, **{k: a.get(k) for k in
                                                                               ("title", "why", "first_step", "minutes", "due")}}
            self.reviews.append(review)
            return {"ok": True, "data": review, "verified": True}
        else:
            raise ToolFailed(f"no such tool {tool}")
        if not r.ok:
            raise ToolFailed(r.error or "verification failed")
        return {"ok": True, "data": r.data, "verified": r.verified}

    def _ledger(self, tool: str, a: dict, item: WorkItem, data: Optional[dict] = None) -> None:
        rec = item.record
        if tool == "pay_bill" and rec and rec.late_fee and rec.due_date and date.fromisoformat(rec.due_date) >= self.now.date():
            self.ledger.append({"type": "late_fee_avoided", "amount": rec.late_fee, "item": item.name,
                                "basis": f"Paid before the due date; the bill adds ${rec.late_fee:.2f} if late."})
        elif tool == "cancel_subscription":
            self.ledger.append({"type": "subscription_cancelled", "amount": a["yearly_cost"], "item": item.name,
                                "basis": f"{a['name']} would have cost ${a['yearly_cost']:.2f} over the next year."})
        elif tool == "send_email" and a["template"] == "dispute_duplicate":
            self.ledger.append({"type": "duplicate_charge_disputed", "amount": a["amount"], "item": item.name,
                                "basis": "Refund requested for a charge taken twice."})
        elif tool == "stage_for_approval" and a["kind"] == "plan_switch":
            self.ledger.append({"type": "plan_switch_pending", "amount": a["saving"], "item": item.name, "pending": True,
                                "approval_id": (data or {}).get("id"),
                                "basis": f"Saves about ${a['saving']:.0f} a year once you approve."})

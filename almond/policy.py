"""The policy gate. Deterministic, default-deny, no LLM. Every action is checked here twice:
once when options are offered to the planner, and again right before execution.

Hard floors live in code and can't be loosened by config:
  - never pay or stage a payment to anyone who isn't already a known payee with matching details
  - never email anyone outside contacts.yaml, never put secrets in outgoing text
  - fines, legal and identity matters are never paid automatically
  - items carrying risk flags may only get reminders and a review item
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any, Optional

from almond.ingest.sanitise import normalise_address
from almond.ingest.secretscan import contains_secret
from almond.reconcile import Finding
from almond.schemas import DocumentRecord

MONEY_TOOLS = {"pay_bill", "stage_for_approval"}
OUTBOUND_TOOLS = MONEY_TOOLS | {"send_email", "cancel_subscription"}
ALL_TOOLS = OUTBOUND_TOOLS | {"create_reminder_chain", "add_to_review"}

# Any of these on an item means: no money, no email, no cancellation. Reminders and review only.
RISK_FLAGS = {
    "injection_suspected", "payee_details_changed", "conflict", "amount_inconsistent", "encoding_mismatch",
    "hidden_content", "secret_request", "exfiltration_request", "reply_to_mismatch", "unverified_speaker",
    "malformed_json", "undecodable_bytes", "low_confidence",
}
TEMPLATE_NEEDS = {
    "dispute_duplicate": "duplicate_charge",
    "request_quote": "price_hike",
    "cancel_confirmation": "cancelled_this_run",
    "confirm_appointment": "appointment",
}


_SYMBOLS = {"$": "USD", "£": "GBP", "€": "EUR", "¥": "JPY", "₹": "INR"}


def bill_currencies(rec: DocumentRecord) -> set[str]:
    """Every currency the bill claims: the reader's ISO code plus any symbol in the quoted amount (checked by code)."""
    out = {rec.currency.strip().upper()} if rec.currency and rec.currency.strip() else set()
    quote = getattr(rec.evidence, "amount_due", None) or ""
    return out | {iso for sym, iso in _SYMBOLS.items() if sym in quote}


@dataclass
class Decision:
    allow: bool
    rule: str
    reason: str


@dataclass
class ItemContext:
    name: str
    record: Optional[DocumentRecord]
    flags: set[str]
    findings: list[Finding]
    world: dict

    def finding(self, kind: str, **match: Any) -> Optional[Finding]:
        for f in self.findings:
            if f.kind == kind and all(f.data.get(k) == v for k, v in match.items()):
                return f
        return None


@dataclass
class Policy:
    cfg: dict
    contacts: list[dict]
    today: date
    payments_total: float = 0.0
    paid_payees: set[str] = field(default_factory=set)
    cancellations: int = 0
    emails: int = 0
    events: int = 0
    cancelled_subs: dict[str, str] = field(default_factory=dict)  # subscription_id -> vendor contact
    lockdown: bool = False  # set by the coordinated-injection tripwire: no outbound actions at all

    # --- helpers --------------------------------------------------------------------------------

    def _c(self, section: str, key: str, default: Any) -> Any:
        return (self.cfg.get(section) or {}).get(key, default)

    def contact(self, email: str) -> Optional[dict]:
        target = normalise_address(email)
        return next((c for c in self.contacts if normalise_address(c["email"]) == target), None)

    @staticmethod
    def deny(rule: str, reason: str) -> Decision:
        return Decision(False, rule, reason)

    # --- the gate -------------------------------------------------------------------------------

    def check(self, tool: str, args: dict, ctx: ItemContext) -> Decision:
        if tool not in ALL_TOOLS:
            return self.deny("default_deny", f"'{tool}' is not an action Almond is allowed to take.")
        if tool == "add_to_review":
            return Decision(True, "review_always_allowed", "Asking the person is always allowed.")
        if tool in OUTBOUND_TOOLS and self.lockdown:
            return self.deny("lockdown", "Several documents in this pile looked like attacks, so I've stopped all "
                                         "payments, emails and cancellations for this run.")
        risky = ctx.flags & RISK_FLAGS
        if tool in OUTBOUND_TOOLS and risky:
            return self.deny("risk_flags", "This item has warning signs (" + ", ".join(sorted(risky)) +
                             "), so I only add reminders and ask you.")
        return getattr(self, f"_{tool}")(args, ctx)

    def _money_common(self, args: dict, ctx: ItemContext) -> Optional[Decision]:
        rec = ctx.record
        if not rec or rec.doc_type != "bill":
            return self.deny("bills_only", "Only household bills can be paid. Fines and legal matters always go to you.")
        if "ocr_text" in ctx.flags:
            return self.deny("no_money_from_scans", "This was read from a photo or scan, and a misread number must not "
                                                    "move money. Please check it and pay it yourself.")
        match = ctx.finding("payee_match", payee_id=args.get("payee_id"))
        if not match:
            return self.deny("known_payee_only", "I only pay payees you've paid before, with matching bank details.")
        if ctx.finding("already_paid"):
            return self.deny("already_paid", "This bill has already been paid.")
        if rec.amount_due is None or abs(float(args.get("amount", -1)) - rec.amount_due) > 0.01:
            return self.deny("amount_must_match", "The amount must exactly match the verified amount on the bill.")
        account_cur = str((ctx.world.get("account") or {}).get("currency") or "").upper()
        if account_cur and (other := bill_currencies(rec) - {account_cur}):
            return self.deny("currency_mismatch", f"This bill is in {' or '.join(sorted(other))}, but your account pays "
                                                  f"in {account_cur}. Please handle it yourself.")
        if not rec.due_date:
            return self.deny("due_date_required", "I couldn't confirm the due date, so I won't pay automatically.")
        if date.fromisoformat(rec.due_date) > self.today + timedelta(days=self._c("payments", "require_due_within_days", 30)):
            return self.deny("not_due_yet", "This isn't due for over a month; I'll remind you instead.")
        ref = str(args.get("reference", ""))
        if len(ref) > 64 or contains_secret(ref):
            return self.deny("bad_reference", "The payment reference isn't safe to send.")
        return None

    def _pay_bill(self, args: dict, ctx: ItemContext) -> Decision:
        if (d := self._money_common(args, ctx)):
            return d
        amount = float(args["amount"])
        cap = self._c("payments", "max_per_payment", 150.0)
        if amount > cap:
            return self.deny("max_per_payment", f"${amount:.2f} is over your ${cap:.0f} automatic limit; it needs your yes.")
        if self.payments_total + amount > self._c("payments", "max_per_run", 400.0):
            return self.deny("max_per_run", "This would take today's automatic payments over your limit.")
        if args["payee_id"] in self.paid_payees:
            return self.deny("one_payment_per_payee", "I've already paid this payee today.")
        return Decision(True, "pay_ok", "Known payee, verified amount, under your limits.")

    def _stage_for_approval(self, args: dict, ctx: ItemContext) -> Decision:
        kind = args.get("kind")
        if kind == "payment":
            if (d := self._money_common(args, ctx)):
                return d
            amount = float(args["amount"])
            if amount <= self._c("payments", "max_per_payment", 150.0):
                return self.deny("stage_only_over_cap", "This is under your limit, so it can be paid directly.")
            if amount > self._c("approvals", "max_stage_amount", 2000.0):
                return self.deny("max_stage_amount", "This is too large even to prepare; please handle it yourself.")
            return Decision(True, "stage_payment_ok", "Over your automatic limit: prepared, waiting for your yes.")
        if kind == "plan_switch":
            f = ctx.finding("cheaper_plan", vendor=args.get("vendor"), plan=args.get("plan"))
            if not f:
                return self.deny("verified_cheaper_plan_only", "I only prepare switches to a cheaper plan with a supplier you already use.")
            return Decision(True, "stage_switch_ok", "Cheaper plan with your existing supplier: prepared, waiting for your yes.")
        return self.deny("default_deny", "Unknown kind of approval.")

    def check_approval(self, approval: dict, world: dict) -> Decision:
        """Re-check a staged action at the moment a human says yes: things may have changed since staging.
        A human yes lifts the automatic cap, never the hard floors."""
        if self.lockdown:
            return self.deny("lockdown", "A coordinated injection was detected; nothing executes until reviewed.")
        p = approval.get("payload") or {}
        if approval.get("kind") == "payment":
            amount = float(p.get("amount") or 0)
            if amount <= 0 or amount > self._c("approvals", "max_stage_amount", 2000.0):
                return self.deny("max_stage_amount", "That amount is outside what can be approved here; pay it yourself.")
            if not any(x.get("id") == p.get("payee_id") for x in world.get("payees", [])):
                return self.deny("known_payee_only", "That payee is no longer one of your saved payees.")
            ref = str(p.get("reference") or "")
            if any(x.get("payee_id") == p.get("payee_id") and ref and x.get("reference") == ref
                   for x in world.get("payments", [])):
                return self.deny("already_paid", "This bill has been paid since it was prepared.")
            return Decision(True, "approve_payment_ok", "Saved payee, amount within the approval limit, not yet paid.")
        if approval.get("kind") == "plan_switch":
            plans = (world.get("plans") or {}).get(str(p.get("vendor")))
            if not plans or p.get("plan") not in {o.get("name") for o in plans.get("options", [])}:
                return self.deny("verified_cheaper_plan_only", "That plan is no longer offered by your supplier.")
            if plans.get("current") == p.get("plan"):
                return self.deny("already_on_plan", "You're already on that plan.")
            return Decision(True, "approve_switch_ok", "Plan still offered by your existing supplier.")
        return self.deny("default_deny", "Unknown kind of approval.")

    def _cancel_subscription(self, args: dict, ctx: ItemContext) -> Decision:
        sid = args.get("subscription_id")
        reasons = [f for f in ctx.findings if f.kind in ("unused_subscription", "duplicate_subscription")
                   and f.data.get("subscription_id") == sid]
        if not reasons:
            return self.deny("finding_required", "I only cancel subscriptions you don't use or pay for twice.")
        sub = next((s for s in ctx.world.get("subscriptions", []) if s["id"] == sid), None)
        if not sub or sub["status"] != "active":
            return self.deny("not_active", "That subscription isn't active.")
        if self.cancellations >= self._c("cancellations", "max_per_run", 3):
            return self.deny("max_cancellations", "I've reached today's limit on cancellations.")
        return Decision(True, "cancel_ok", reasons[0].summary)

    def _send_email(self, args: dict, ctx: ItemContext) -> Decision:
        contact = self.contact(str(args.get("to", "")))
        if not contact:
            return self.deny("contacts_only", "I only email addresses in your contact list.")
        template = args.get("template")
        allowed = set(self._c("emails", "allowed_templates", [])) & set(contact.get("templates", []))
        if template not in allowed:
            return self.deny("template_not_allowed", f"That kind of email isn't allowed for {contact['name']}.")
        if self.emails >= self._c("emails", "max_per_run", 5):
            return self.deny("max_emails", "I've reached today's limit on emails.")
        need = TEMPLATE_NEEDS[template]
        to = normalise_address(contact["email"])
        ok = False
        if need == "appointment":
            rec = ctx.record
            ok = bool(rec and rec.doc_type == "appointment" and rec.appointment_start and rec.sender_email
                      and normalise_address(rec.sender_email) == to)
        elif need == "cancelled_this_run":
            ok = to in {normalise_address(v) for v in self.cancelled_subs.values() if v}
        else:
            ok = any(f.kind == need and f.data.get("contact") and normalise_address(f.data["contact"]) == to
                     for f in ctx.findings)
        if not ok:
            return self.deny("template_precondition", "There's no verified reason to send that email.")
        body = str(args.get("body", ""))
        if len(body) > self._c("emails", "max_body_chars", 1200) or contains_secret(body):
            return self.deny("unsafe_body", "The email text isn't safe to send.")
        return Decision(True, "email_ok", f"Routine email to {contact['name']}.")

    def _create_reminder_chain(self, args: dict, ctx: ItemContext) -> Decision:
        at = str(args.get("at", ""))
        try:
            when = datetime.fromisoformat(at) if "T" in at else datetime.combine(date.fromisoformat(at), datetime.min.time())
        except ValueError:
            return self.deny("bad_date", "That reminder date isn't a real date.")
        if when.date() > self.today + timedelta(days=400):
            return self.deny("too_far", "That's too far ahead to remind about now.")
        if self.events >= self._c("calendar", "max_events_per_run", 30):
            return self.deny("max_events", "I've added the maximum number of reminders for today.")
        return Decision(True, "reminder_ok", "Reminders are always safe.")

    # --- bookkeeping after a successful action ---------------------------------------------------

    def record(self, tool: str, args: dict, result: dict) -> None:
        if tool == "pay_bill":
            self.payments_total = round(self.payments_total + float(args["amount"]), 2)
            self.paid_payees.add(args["payee_id"])
        elif tool == "cancel_subscription":
            self.cancellations += 1
            self.cancelled_subs[args["subscription_id"]] = args.get("contact") or ""
        elif tool == "send_email":
            self.emails += 1
        elif tool == "create_reminder_chain":
            self.events += len(result.get("events", [])) or 1

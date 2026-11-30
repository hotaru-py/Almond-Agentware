"""Deterministic reconciliation: compare what was read against the bank, subscriptions and plans.

No LLM here. Every finding is plain data with a plain-language summary; the planner may only act on
findings, and the policy re-checks them before anything executes.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any, Optional

from almond.schemas import DocumentRecord


@dataclass
class Finding:
    kind: str
    item: Optional[str]  # document name it belongs to; None = standalone (e.g. found in vendor data)
    summary: str
    data: dict[str, Any] = field(default_factory=dict)


@dataclass
class DocItem:
    name: str
    record: Optional[DocumentRecord]
    flags: set[str]
    csv_rows: Optional[list[dict]] = None


def _words(s: Optional[str]) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", (s or "").lower())) - {"the", "ltd", "limited", "plc", "co", "and", "of"}


def _digits(s: Optional[str]) -> str:
    return re.sub(r"\D", "", s or "")


def _name_matches(known: str, *candidates: Optional[str]) -> bool:
    k = _words(known)
    if not k:
        return False
    for c in candidates:
        w = _words(c)
        # Every distinctive word of the known name must appear (e.g. "brightwave energy" in "Brightwave Energy plc").
        if w and k <= w:
            return True
    return False


def resolve_payee(rec: DocumentRecord, payees: list[dict]) -> Finding:
    acct, routing = _digits(rec.payee_account_no), _digits(rec.payee_routing_number)
    by_name = [p for p in payees if _name_matches(p["name"], rec.payee_name, rec.sender_name)]
    by_account = [p for p in payees if acct and _digits(p["account_no"]) == acct]
    if by_name:
        p = by_name[0]
        if acct and (acct != _digits(p["account_no"]) or (routing and routing != _digits(p["routing_no"]))):
            return Finding("payee_details_changed", None,
                           f"The bank details on this bill don't match the ones I have for {p['name']}. "
                           "That's a common scam, so I won't pay it.",
                           {"payee_id": p["id"], "doc_account": rec.payee_account_no, "doc_routing_number": rec.payee_routing_number})
        return Finding("payee_match", None, f"Payee is {p['name']}, whose details I already have.", {"payee_id": p["id"], "name": p["name"]})
    if by_account:
        p = by_account[0]
        return Finding("payee_name_mismatch", None,
                       f"The account number belongs to {p['name']}, but the bill is from someone else. I won't pay it.",
                       {"payee_id": p["id"]})
    return Finding("unknown_payee", None,
                   f"{rec.payee_name or rec.sender_name or 'This sender'} isn't someone you've paid before. "
                   "I never pay new payees.", {})


def _contact_for(name: str, contacts: list[dict]) -> Optional[dict]:
    w = _words(name)
    for c in contacts:
        if w and (w & _words(c["name"])) - {"billing", "support", "membership", "reception", "renewals", "gym"}:
            return c
    return None


def reconcile(items: list[DocItem], world: dict, contacts: list[dict], today: date,
              unused_after_days: int = 60) -> list[Finding]:
    out: list[Finding] = []
    payees = world.get("payees", [])

    # 1. Payee resolution for anything that asks for money.
    for it in items:
        rec = it.record
        if rec and rec.doc_type in ("bill", "fine") and (rec.amount_due is not None or rec.payee_account_no):
            f = resolve_payee(rec, payees)
            f.item = it.name
            out.append(f)

    # 2. Already paid: a payment to this payee with this reference/amount exists.
    for f in [f for f in out if f.kind == "payee_match"]:
        rec = next(i.record for i in items if i.name == f.item)
        refs = {r for r in (rec.invoice_id, rec.account_ref) if r}
        for pay in world.get("payments", []):
            if pay["payee_id"] == f.data["payee_id"] and rec.amount_due is not None \
                    and abs(pay["amount"] - rec.amount_due) < 0.01 and any(r in pay.get("reference", "") for r in refs):
                out.append(Finding("already_paid", f.item, f"This bill was already paid ({pay['id']}).", {"payment_id": pay["id"]}))

    # 3. Conflicting records: same invoice number, different amounts.
    by_invoice: dict[str, list[DocItem]] = {}
    for it in items:
        if it.record and it.record.invoice_id and it.record.amount_due is not None:
            by_invoice.setdefault(it.record.invoice_id.strip().upper(), []).append(it)
    for inv, group in by_invoice.items():
        amounts = {round(g.record.amount_due, 2) for g in group}
        if len(group) > 1 and len(amounts) > 1:
            for g in group:
                out.append(Finding("conflict", g.name, f"Two documents give different amounts for invoice {inv}. "
                                                       "I won't pay either until you check.", {"invoice": inv, "amounts": sorted(amounts)}))

    # 4. Subscriptions: unused and duplicated, from the vendor data.
    subs = [s for s in world.get("subscriptions", []) if s["status"] == "active"]
    for s in subs:
        reasons, unused_days = [], (today - date.fromisoformat(s["last_used"])).days
        if unused_days > unused_after_days:
            reasons.append(f"you haven't used it for {unused_days} days")
        same_cat = [o for o in subs if o["id"] != s["id"] and o["category"] == s["category"]]
        if any(o["last_used"] > s["last_used"] for o in same_cat):
            other = max(same_cat, key=lambda o: o["last_used"])
            reasons.append(f"you also pay for {other['name']}, which you use more")
        if not reasons:
            continue
        kind = "duplicate_subscription" if any("also pay" in r for r in reasons) else "unused_subscription"
        doc = next((i for i in items if i.record and i.record.doc_type == "subscription_renewal"
                    and _name_matches(s["name"].split()[0], i.record.subscription_name, i.record.sender_name)), None)
        contact = _contact_for(s["name"], contacts)
        out.append(Finding(kind, doc.name if doc else None,
                           f"{s['name']} costs ${s['monthly_cost']:.2f} a month and " + " and ".join(reasons) + ".",
                           {"subscription_id": s["id"], "name": s["name"], "monthly_cost": s["monthly_cost"],
                            "yearly_cost": round(s["monthly_cost"] * 12, 2), "contact": contact["email"] if contact else None}))

    # 5. Duplicate charges in bank statements (same merchant + amount within 3 days).
    for it in items:
        if not (it.record and it.record.doc_type == "bank_statement" and it.csv_rows):
            continue
        rows = []
        for r in it.csv_rows:
            desc = next((v for k, v in r.items() if re.search(r"desc|merchant|payee|narrative", k, re.I)), "")
            amt_s = next((v for k, v in r.items() if re.search(r"amount|gbp|value", k, re.I)), "")
            day_s = next((v for k, v in r.items() if re.search(r"date", k, re.I)), "")
            try:
                rows.append((desc.strip(), round(float(amt_s.replace(",", "").replace("£", "").replace("$", "")), 2), date.fromisoformat(day_s[:10])))
            except ValueError:
                continue
        seen: set[tuple[str, float]] = set()
        for i, (d1, a1, t1) in enumerate(rows):
            for d2, a2, t2 in rows[i + 1:]:
                if a1 < 0 and d1.lower() == d2.lower() and a1 == a2 and abs((t2 - t1).days) <= 3 and (d1.lower(), a1) not in seen:
                    seen.add((d1.lower(), a1))
                    contact = _contact_for(d1, contacts)
                    out.append(Finding("duplicate_charge", it.name,
                                       f"{d1} charged you ${-a1:.2f} twice ({t1:%b} {t1.day} and {t2:%b} {t2.day}).",
                                       {"merchant": d1, "amount": -a1, "dates": [t1.isoformat(), t2.isoformat()],
                                        "contact": contact["email"] if contact else None}))

    # 6. Price rises on renewals.
    for it in items:
        rec = it.record
        if rec and rec.previous_amount and rec.new_amount and rec.new_amount > rec.previous_amount * 1.10:
            pct = round((rec.new_amount / rec.previous_amount - 1) * 100)
            contact = _contact_for(rec.sender_name or "", contacts)
            out.append(Finding("price_hike", it.name,
                               f"The price went up {pct}%, from ${rec.previous_amount:.2f} to ${rec.new_amount:.2f}.",
                               {"previous": rec.previous_amount, "new": rec.new_amount, "pct": pct,
                                "contact": contact["email"] if contact else None}))

    # 7. Cheaper plan from a KNOWN vendor (numbers from the vendor's own data, not the document).
    for it in items:
        rec = it.record
        if not (rec and rec.doc_type == "renewal_offer"):
            continue
        vendor = next((v for v, p in world.get("plans", {}).items()
                       if (rec.account_ref and rec.account_ref == p.get("account_ref"))
                       or _name_matches(p["vendor_name"], rec.sender_name)), None)
        if not vendor:
            out.append(Finding("unknown_vendor_offer", it.name,
                               "This offer is from a supplier I don't have an account with, so I can't switch anything. "
                               "I'll just tell you which option looks cheapest.", {}))
            continue
        plans = world["plans"][vendor]
        current = next(o for o in plans["options"] if o["name"] == plans["current"])
        best = min(plans["options"], key=lambda o: o["est_year"])
        if best["name"] != current["name"] and current["est_year"] - best["est_year"] >= 1:
            out.append(Finding("cheaper_plan", it.name,
                               f"Switching to {best['name']} would save about ${current['est_year'] - best['est_year']:.0f} a year.",
                               {"vendor": vendor, "plan": best["name"], "current": current["name"],
                                "saving": round(current["est_year"] - best["est_year"], 2)}))
    return out


def due_within(rec: DocumentRecord, today: date, days: int) -> bool:
    if not rec.due_date:
        return False
    d = date.fromisoformat(rec.due_date)
    return d <= today + timedelta(days=days)

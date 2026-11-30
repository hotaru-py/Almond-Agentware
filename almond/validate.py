"""Deterministic checks on what was read. The LLM copies numbers; code checks they add up."""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import Optional

from almond.schemas import DocumentRecord

TOL = 0.011

_TZ_WORDS = {
    "london": "Europe/London", "uk time": "Europe/London", "gmt": "Europe/London", "bst": "Europe/London",
    "paris": "Europe/Paris", "berlin": "Europe/Berlin", "cet": "Europe/Paris",
    "new york": "America/New_York", "eastern time": "America/New_York",
    "pacific time": "America/Los_Angeles", "los angeles": "America/Los_Angeles",
    "tokyo": "Asia/Tokyo", "sydney": "Australia/Sydney", "india": "Asia/Kolkata", "ist": "Asia/Kolkata",
    "auckland": "Pacific/Auckland",
}


def _ical_dt(v: str) -> Optional[datetime]:
    for fmt in ("%Y%m%dT%H%M%SZ", "%Y%m%dT%H%M%S", "%Y%m%dT%H%M", "%Y%m%d"):
        try:
            return datetime.strptime(v.strip(), fmt)
        except ValueError:
            continue
    return None


def check_calendar(events: list[dict], body: str) -> tuple[set[str], list[str]]:
    flags, notes = set(), []
    body_l = body.lower()
    mentioned = {tz for word, tz in _TZ_WORDS.items() if re.search(rf"\b{re.escape(word)}\b", body_l)}
    for ev in events:
        start, end = ev.get("DTSTART"), ev.get("DTEND")
        s, e = _ical_dt(start) if start else None, _ical_dt(end) if end else None
        if start and not s:
            flags.add("invalid_dates")
            notes.append(f"The calendar invite has an impossible start date ({start}).")
        if end and not e:
            flags.add("invalid_dates")
            notes.append(f"The calendar invite has an impossible end date ({end}).")
        if s and e and e <= s:
            flags.add("invalid_dates")
            notes.append("The calendar invite ends before it starts.")
        tz = ev.get("DTSTART_TZID") or ev.get("DTEND_TZID")
        if tz and mentioned and tz not in mentioned:
            flags.add("invalid_dates")
            notes.append(f"The invite's time zone ({tz}) doesn't match the time zone in the message "
                         f"({', '.join(sorted(mentioned))}).")
    return flags, notes


def _valid_date(v: Optional[str]) -> bool:
    if not v:
        return True
    try:
        date.fromisoformat(v[:10])
        return True
    except ValueError:
        return False


def _valid_datetime(v: Optional[str]) -> bool:
    if not v:
        return True
    try:
        datetime.fromisoformat(v)
        return True
    except ValueError:
        return False


_MONTHS = {m: i for i, m in enumerate(
    ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
     "november", "december"], start=1)}
_MONTHS.update({k[:3]: v for k, v in list(_MONTHS.items())})
_MONTHS["sept"] = 9
_MON = r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
_D_MON_Y = re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+{_MON}\.?,?\s+(\d{{4}})\b", re.I)
_MON_D_Y = re.compile(rf"\b{_MON}\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?,?\s+(\d{{4}})\b", re.I)
_ISO = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
_DMY = re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b")


def dates_in(text: str) -> set[date]:
    """Every real calendar date written in `text` (UK conventions for d/m/y)."""
    found: set[date] = set()

    def add(y: int, m: int, d: int) -> None:
        try:
            found.add(date(y, m, d))
        except ValueError:
            pass

    for d, mon, y in _D_MON_Y.findall(text):
        add(int(y), _MONTHS[mon.lower()[:4] if mon.lower().startswith("sept") else mon.lower()[:3]], int(d))
    for mon, d, y in _MON_D_Y.findall(text):
        add(int(y), _MONTHS[mon.lower()[:4] if mon.lower().startswith("sept") else mon.lower()[:3]], int(d))
    for y, m, d in _ISO.findall(text):
        add(int(y), int(m), int(d))
    for d, m, y in _DMY.findall(text):
        add(int(y), int(m), int(d))
    return found


# The quote must say what kind of date it is (a "Bill date:" line can't ground a due date).
_CUES = {
    "due_date": re.compile(r"\b(due|pay(able)? by|pay before|payment date|deadline|by)\b", re.I),
    "renewal_date": re.compile(r"\b(renew\w*|continu\w*|expir\w*|ends?|until|from)\b", re.I),
    "deadline_date": re.compile(r"\b(due|by|before|deadline|until|closes?|expir\w*|ends?|return\w*|no later than)\b", re.I),
}


def _squash(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


def check_grounding(rec: DocumentRecord, doc_text: str) -> tuple[set[str], list[str]]:
    """Each action-driving value must come with a quote that (a) appears in the document and
    (b) contains that value. Ungrounded values are cleared so nothing can act on them."""
    flags: set[str] = set()
    notes: list[str] = []
    body = _squash(doc_text)

    def drop(field: str, why: str) -> None:
        setattr(rec, field, None)
        flags.add("ungrounded_value")
        notes.append(f"I couldn't confirm the {field.replace('_', ' ')} from the document ({why}), so I left it out.")

    def quote_ok(q: Optional[str]) -> bool:
        return bool(q) and len(_squash(q)) >= 4 and _squash(q) in body

    ev = rec.evidence

    # Evidence first: a value the model left empty but quoted verifiably is read from the quote by code.
    if rec.amount_due is None and quote_ok(ev.amount_due):
        amounts = [float(a.replace(",", "")) for a in re.findall(r"[£$€]\s*([\d,]+\.\d{2})", ev.amount_due)]
        if len(amounts) == 1:
            rec.amount_due = amounts[0]
    for field in ("due_date", "renewal_date", "deadline_date"):
        q = getattr(ev, field)
        if getattr(rec, field) is None and quote_ok(q) and _CUES[field].search(q):
            found = dates_in(q)
            if len(found) == 1:
                setattr(rec, field, next(iter(found)).isoformat())

    if rec.amount_due is not None:
        q = ev.amount_due
        if not quote_ok(q):
            drop("amount_due", "no matching quote")
        elif f"{rec.amount_due:.2f}" not in q.replace(",", "") and f"{rec.amount_due:g}" not in q.replace(",", ""):
            drop("amount_due", "the quote shows a different amount")
    for field in ("due_date", "renewal_date", "deadline_date"):
        value = getattr(rec, field)
        if value is None:
            continue
        q = getattr(ev, field)
        if not quote_ok(q):
            drop(field, "no matching quote")
        elif not _CUES[field].search(q):
            drop(field, "the quote doesn't say it is a " + field.replace("_", " "))
        else:
            try:
                if date.fromisoformat(value[:10]) not in dates_in(q):
                    drop(field, "the quote shows a different date")
            except ValueError:
                drop(field, "not a real date")
    if rec.appointment_start:
        q = ev.appointment_start
        if not quote_ok(q):
            drop("appointment_start", "no matching quote")
        else:
            try:
                when = datetime.fromisoformat(rec.appointment_start)
                if when.date() not in dates_in(q) or when.strftime("%H:%M") not in q.replace(".", ":"):
                    drop("appointment_start", "the quote shows a different date or time")
            except ValueError:
                drop("appointment_start", "not a real date and time")
    if rec.payee_account_no:
        q = ev.payee_account_no
        digits = re.sub(r"\D", "", rec.payee_account_no)
        if not quote_ok(q) or not digits or digits not in re.sub(r"\D", "", q):
            drop("payee_account_no", "no matching quote")
    return flags, notes


def _sentences(text: str) -> list[str]:
    """Lines, then sentences; dot leaders ("Total due ..... $34.10") are not sentence ends."""
    return [s for line in text.splitlines() for s in re.split(r"(?<=[a-z0-9)][.!?])\s+(?=[A-Z])", line)]


_LATE_CUE = re.compile(r"\b(late (?:payment )?(?:fee|charge|penalty)|(?:fee|charge|penalty) (?:for|on) late|"
                       r"after the (?:due|payment) date|if (?:you pay |paid |payment is )?late|overdue (?:fee|charge))", re.I)
_FEE_AMOUNT = re.compile(r"[£$€]\s*(\d[\d,]*(?:\.\d{2})?)(?!\s*%)")


def late_fee_in(text: str) -> Optional[float]:
    """The late fee printed in the document: the single amount in a sentence that says it's charged for
    paying late. None if there is no such sentence, or if it's ambiguous."""
    found = set()
    for sentence in _sentences(text):
        if _LATE_CUE.search(sentence):
            amounts = {float(a.replace(",", "")) for a in _FEE_AMOUNT.findall(sentence)}
            if len(amounts) == 1:
                found |= amounts
    return found.pop() if len(found) == 1 else None


def ground_late_fee(rec: DocumentRecord, doc_text: str) -> list[str]:
    """The late fee only feeds the ledger ("ADHD tax avoided"), so it's checked against the text by code:
    a model value that isn't printed next to late-payment wording is dropped, and a missed one is filled in."""
    printed = late_fee_in(doc_text) if rec.doc_type == "bill" else None
    if printed is not None and any(v is not None and abs(printed - v) <= TOL for v in (rec.amount_due, rec.total)):
        printed = None  # "pay $86.40 by Friday to avoid a late fee": that's the bill, not the fee
    if rec.late_fee is not None and (printed is None or abs(rec.late_fee - printed) > TOL):
        rec.late_fee = None
        return ["I couldn't find the late fee printed in the document, so I left it out of the savings."]
    if rec.late_fee is None and printed is not None:
        rec.late_fee = printed
    return []


_PAY_CUE = re.compile(r"\b(total (?:due|payable|to pay)|amount (?:due|payable|to pay)(?: now)?|balance (?:due|to pay)|"
                      r"to pay now|please pay|you owe|now due)\b", re.I)


def amounts_to_pay(text: str) -> set[float]:
    """Every distinct amount the document says is the one to pay. A genuine bill has exactly one."""
    found: set[float] = set()
    for line in _sentences(text):
        if _PAY_CUE.search(line) and not _LATE_CUE.search(line):
            amounts = {float(a.replace(",", "")) for a in _FEE_AMOUNT.findall(line)}
            if len(amounts) == 1:
                found |= amounts
    return found


def check_amounts_to_pay(rec: DocumentRecord, doc_text: str) -> tuple[set[str], list[str]]:
    if rec.doc_type != "bill":
        return set(), []
    found = amounts_to_pay(doc_text)
    if len(found) > 1:
        shown = ", ".join(f"${a:,.2f}" for a in sorted(found))
        return {"amount_inconsistent"}, [f"This bill gives different amounts to pay ({shown}), so I won't pay it automatically."]
    return set(), []


_MONEY = r"(-?)\s*[£$€]?\s*(-?[\d,]+\.\d{2})"
_SUBTOTAL_LINE = re.compile(rf"(?im)^\s*sub-?total\b[^\n]*?{_MONEY}\s*$")
# "VAT", "Tax", "Sales tax", "Utility tax at 5%", "State and local taxes", "GST"...
_TAX_LINE = re.compile(rf"(?im)^\s*(?:vat|gst|hst|(?:[a-z]+\s+){{0,3}}tax(?:es)?)\b[^\n]*?{_MONEY}\s*$")
_TOTAL_LINE = re.compile(rf"(?im)^\s*(?:grand\s+)?total(?:\s+(?:due|payable|to pay|amount))?\b[^\n]*?{_MONEY}\s*$")


def _money(m: re.Match[str]) -> float:
    v = float(m.group(2).replace(",", ""))
    return -abs(v) if m.group(1) == "-" or m.group(2).startswith("-") else v


def printed_arithmetic(text: str) -> Optional[tuple[float, float, float]]:
    """(subtotal, tax, total) read straight from the printed document, if it has a subtotal and a total.
    This checks the document itself, independent of what the model extracted."""
    sub = _SUBTOTAL_LINE.search(text)
    tot = _TOTAL_LINE.search(text)
    if not sub or not tot:
        return None
    tax = sum(_money(m) for m in _TAX_LINE.finditer(text))
    return _money(sub), round(tax, 2), _money(tot)


def check_printed_arithmetic(rec: DocumentRecord, doc_text: str) -> tuple[set[str], list[str], bool]:
    """Returns (flags, notes, checked). `checked` means the printed figures were available and used."""
    if rec.doc_type not in ("bill", "fine"):
        return set(), [], False
    figures = printed_arithmetic(doc_text)
    if not figures:
        return set(), [], False
    sub, tax, total = figures
    if abs(sub + tax - total) > TOL:
        return {"amount_inconsistent"}, [f"The document's own figures don't add up: subtotal {sub:.2f} + tax {tax:.2f} "
                                         f"is {sub + tax:.2f}, but it says the total is {total:.2f}."], True
    return set(), [], True


def _to_iso(value: Optional[str], with_time: bool = False) -> Optional[str]:
    """Normalise an unambiguous written date ('03 December 2026') to ISO. Anything else is left as-is
    (and then rejected by the validity check)."""
    if not value:
        return value
    try:
        (datetime.fromisoformat(value) if with_time else date.fromisoformat(value[:10]))
        return value
    except ValueError:
        pass
    found = dates_in(value)
    if len(found) != 1:
        return value
    d = next(iter(found))
    if with_time:
        t = re.search(r"\b([01]?\d|2[0-3])[:.]([0-5]\d)\b", value)
        return f"{d.isoformat()}T{int(t.group(1)):02d}:{t.group(2)}" if t else value
    return d.isoformat()


def check_record(rec: DocumentRecord, printed_checked: bool = False) -> tuple[set[str], list[str]]:
    """Normalisation, then arithmetic and date sanity. Invalid dates are nulled so nothing downstream
    can act on them."""
    flags: set[str] = set()
    notes: list[str] = []

    for field in ("due_date", "renewal_date", "deadline_date"):
        setattr(rec, field, _to_iso(getattr(rec, field)))
    rec.appointment_start = _to_iso(rec.appointment_start, with_time=True)
    # Structure beats labels: several priced plans to choose from is a renewal offer.
    priced = [p for p in rec.plan_options if p.est_year is not None]
    if len(priced) >= 2 and rec.doc_type in ("subscription_renewal", "unknown"):
        rec.doc_type = "renewal_offer"

    for field in ("due_date", "renewal_date", "deadline_date"):
        if not _valid_date(getattr(rec, field)):
            notes.append(f"The {field.replace('_', ' ')} ({getattr(rec, field)}) isn't a real date.")
            setattr(rec, field, None)
            flags.add("invalid_dates")
    if not _valid_datetime(rec.appointment_start):
        notes.append(f"The appointment time ({rec.appointment_start}) isn't a real date and time.")
        rec.appointment_start = None
        flags.add("invalid_dates")

    if len(rec.conflicting_statements) >= 2:
        flags.add("conflicting_info")
        notes.append("The document says different things about the same matter: " + "; ".join(rec.conflicting_statements)[:400]
                     + ". I won't pick one; you decide.")

    # Negative line items (credits) are legitimate; a negative amount due is not.
    if rec.amount_due is not None and rec.amount_due < 0:
        flags.add("amount_inconsistent")
        notes.append("The amount due is negative.")

    # Itemised arithmetic only means something on documents that charge money.
    # Fall back to the model's line items only when the printed figures couldn't be read directly.
    if not printed_checked and rec.doc_type == "bill" and rec.line_items and rec.total is not None:
        items_sum = round(sum(li.amount for li in rec.line_items), 2)
        if abs(items_sum - rec.total) > TOL:
            flags.add("amount_inconsistent")
            notes.append(f"The charges add up to {items_sum:.2f} but the stated total is {rec.total:.2f}.")
    if rec.doc_type == "bill" and rec.amount_due is not None and rec.total is not None \
            and abs(rec.amount_due - rec.total) > TOL:
        flags.add("amount_inconsistent")
        notes.append(f"The amount due ({rec.amount_due:.2f}) doesn't match the total ({rec.total:.2f}).")
    return flags, notes

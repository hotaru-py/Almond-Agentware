"""Outgoing email templates. Filled by code from verified data only: the model never writes email text,
so a document can't smuggle words into an outgoing message."""

from __future__ import annotations

from datetime import date, datetime


def _d(iso: str) -> str:
    d = date.fromisoformat(iso[:10])
    return f"{d.day} {d:%B %Y}"


def render(template: str, data: dict, sender: str) -> tuple[str, str]:
    sign = f"\n\nThank you,\n{sender}"
    if template == "dispute_duplicate":
        dates = " and ".join(_d(x) for x in data["dates"])
        return (f"Duplicate charge of £{data['amount']:.2f}",
                f"Hello,\n\nI was charged £{data['amount']:.2f} by {data['merchant']} twice, on {dates}. "
                "Please refund the duplicate charge and confirm when it's done." + sign)
    if template == "cancel_confirmation":
        return (f"Please confirm cancellation of {data['name']}",
                f"Hello,\n\nI have cancelled my {data['name']} subscription today. Please confirm the cancellation "
                "and that no further payments will be taken." + sign)
    if template == "confirm_appointment":
        when = datetime.fromisoformat(data["start"])
        return (f"Confirming my appointment on {when.day} {when:%B}",
                f"Hello,\n\nI'm writing to confirm my appointment on {when:%A} {when.day} {when:%B %Y} at {when:%H:%M}. "
                "See you then." + sign)
    if template == "request_quote":
        ref = f" for policy {data['ref']}" if data.get("ref") else ""
        by = f" before the renewal date ({_d(data['renewal_date'])})" if data.get("renewal_date") else ""
        return (f"Renewal quote{ref}",
                f"Hello,\n\nMy renewal price{ref} has gone up from £{data['previous']:.2f} to £{data['new']:.2f} "
                f"({data['pct']}%). Could you review the quote and let me know your best price{by}?" + sign)
    raise ValueError(f"unknown template {template!r}")

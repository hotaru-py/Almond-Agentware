"""The Today card as a calm web page (out/today.html): decisions first, then small to-dos, then what's done.

Same content as today.md. Every string that came from a document or a model is HTML-escaped, and the page
has no scripts and loads nothing from the network.
"""

from __future__ import annotations

from datetime import date
from html import escape as e
from typing import Optional

_CSS = """
:root{--bg:#faf8f4;--card:#fff;--ink:#2b2a28;--muted:#6f6a62;--line:#e7e2d9;--accent:#3d7a5c;--accent-bg:#e9f3ed;--warn:#9a5b13;--warn-bg:#fbf1e3}
@media (prefers-color-scheme:dark){:root{--bg:#1c1b19;--card:#262522;--ink:#ece8e1;--muted:#a59f95;--line:#3a3833;--accent:#7cc39c;--accent-bg:#20352a;--warn:#e7b26d;--warn-bg:#3a2d1c}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:17px/1.55 system-ui,-apple-system,"Segoe UI",sans-serif}
main{max-width:640px;margin:0 auto;padding:32px 16px 64px}
h1{font-size:1.6rem;margin:0 0 4px}
p.intro{color:var(--muted);margin:0 0 8px}
h2{font-size:.8rem;letter-spacing:.08em;text-transform:uppercase;color:var(--muted);margin:32px 0 10px}
.card{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:16px 18px;margin:0 0 12px}
.yes{border-left:4px solid var(--accent)}
code{background:var(--accent-bg);color:var(--accent);padding:2px 8px;border-radius:6px;font-size:.9rem}
.todo h3{margin:0 0 4px;font-size:1.05rem}
.meta{color:var(--muted);font-size:.9rem}
.first{margin:10px 0 2px}
.why{color:var(--muted);font-size:.92rem;margin:4px 0 0}
.halt{background:var(--warn-bg);color:var(--warn);border-radius:12px;padding:12px 16px;margin:16px 0}
.tax{background:var(--accent-bg);border-radius:14px;padding:20px;text-align:center}
.tax b{display:block;font-size:2.4rem;line-height:1.2;color:var(--accent)}
details{margin-top:4px}summary{cursor:pointer;color:var(--muted)}
ul{padding-left:20px;margin:8px 0}li{margin:2px 0}a{color:var(--accent)}
"""


def _day(iso: Optional[str]) -> str:
    if not iso:
        return ""
    d = date.fromisoformat(iso[:10])
    return f"{d:%a} {d.day} {d:%b}"


def render_html(*, title: str, intro: str, halted: Optional[str], pending: list[dict], todos: list[dict], more: int,
                handled: list[str], avoided: float, waiting: float, ics: list[str],
                breakdown: Optional[list[str]] = None, done_summary: str = "") -> str:
    h = ["<!doctype html>", "<html lang=en><head><meta charset=utf-8>",
         "<meta name=viewport content='width=device-width,initial-scale=1'>",
         f"<title>{e(title)}</title><style>{_CSS}</style></head><body><main>",
         f"<h1>{e(title)}</h1>", f"<p class=intro>{e(intro)}</p>"]
    if halted:
        h.append(f"<div class=halt>I stopped early: {e(halted)}. Nothing else was changed after that point.</div>")
    if pending:
        h.append("<h2>Ready for a yes</h2>")
        for a in pending:
            p = a["payload"]
            to = f" to {p['payee_name']}" if p.get("payee_name") else ""
            what = (f"Pay £{float(p['amount']):.2f}{to} (ref {p.get('reference', '')})" if a["kind"] == "payment"
                    else f"Switch {str(p['vendor']).title()} to {p['plan']}")
            h.append(f"<div class='card yes'><b>{e(what)}</b><p class=why>{e(a['reason'])}.</p>"
                     f"<p class=first>Say yes with <code>almond approve {e(a['id'])}</code></p></div>")
    if todos:
        h.append(f"<h2>Your to-dos ({len(todos)} for now)</h2>")
        for r in todos:
            due = f" · by {_day(r['due'])}" if r.get("due") else ""
            h.append(f"<div class='card todo'><h3>{e(str(r['title']))}</h3>"
                     f"<div class=meta>about {e(str(r.get('minutes') or 5))} min{e(due)}</div>"
                     f"<p class=first><b>First step:</b> {e(str(r.get('first_step') or 'Open it and have a look'))}</p>"
                     f"<p class=why>{e(str(r.get('why') or ''))}</p></div>")
        if more:
            h.append(f"<p class=meta>{more} more can wait; they're in out/review.json.</p>")
    h.append("<h2>ADHD tax avoided</h2>")
    h.append(f"<div class=tax><b>£{avoided:,.2f}</b>this time"
             + (f", plus £{waiting:,.2f} once you say yes." if waiting else ".") + "</div>")
    if breakdown:
        h.append("<ul class=meta>" + "".join(f"<li>{e(x)}</li>" for x in breakdown) + "</ul>")
    if handled:
        summary = (done_summary + ". Nothing for you to do") if done_summary else f"{len(handled)} things done, nothing for you to do"
        h.append(f"<h2>What I handled</h2><details><summary>{e(summary)}</summary><ul>"
                 + "".join(f"<li>{e(x)}</li>" for x in handled) + "</ul>")
        if ics:
            h.append("<p class=meta>Calendar files: " + ", ".join(f"<a href='calendar/{e(n)}'>{e(n)}</a>" for n in ics) + "</p>")
        h.append("</details>")
    h.append("</main></body></html>")
    return "\n".join(h)

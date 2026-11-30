"""The Today card as a calm web page (out/today.html): decisions first, then small to-dos, then what's done.

Same content as today.md, in the dashboard's look (almond browns, dark). Every string that came from a
document or a model is HTML-escaped, and the page has no scripts and loads nothing from the network.
"""

from __future__ import annotations

from datetime import date
from html import escape as e
from typing import Optional

_LOGO = ("<svg viewBox='0 0 24 24' fill='none' stroke='currentColor' stroke-width='1.6' stroke-linecap='round' "
         "stroke-linejoin='round' aria-hidden='true'><g transform='rotate(-24 12 12)'><path d='M12 2.6C16.4 5.6 18.6 10.4 "
         "18 14.6C17.4 18.6 14.9 21.4 12 21.4C9.1 21.4 6.6 18.6 6 14.6C5.4 10.4 7.6 5.6 12 2.6Z'/><path d='M12 5.2C11.2 9.5 "
         "11.2 14.5 12 19' stroke-width='1.2'/></g></svg>")

_CSS = """
:root{--bg:#1a120c;--box:#241a12;--box2:#2d2117;--ink:#f4e9d6;--ink2:#bfa98f;--ink3:#8f7b66;--line:#3a2b1e;
--accent:#e6b57c;--on-accent:#24170d;--good:#b5c77e;--bad:#ec7a64;color-scheme:dark}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI Variable Text","Segoe UI",system-ui,sans-serif;-webkit-font-smoothing:antialiased}
main{max-width:720px;margin:0 auto;padding:40px 24px 72px}
.top{display:flex;align-items:center;gap:12px;margin-bottom:28px}
.logo{width:36px;height:36px;border-radius:50%;background:var(--ink);color:var(--bg);display:flex;align-items:center;justify-content:center;flex:none}
.logo svg{width:22px;height:22px}.brand{font-weight:600;font-size:17px}
h1{font-size:clamp(34px,5vw,48px);font-weight:600;letter-spacing:-.035em;line-height:1.05;margin:0 0 10px}
.intro{font-size:19px;color:var(--ink2);margin:0}
section{margin-top:40px}
h2{display:flex;align-items:baseline;gap:10px;font-size:14px;font-weight:600;color:var(--ink2);margin:0 0 14px}
h2 .count{font-size:12px;padding:2px 9px;border-radius:999px;background:var(--box2);color:var(--ink)}
.box{background:var(--box);border:1px solid var(--line);border-radius:20px;padding:20px 22px;margin:0 0 12px}
.yes{border-left:4px solid var(--accent)}
.box h3{font-size:19px;font-weight:600;letter-spacing:-.01em;margin:0 0 6px}
.why{color:var(--ink2);margin:0}
.chips{display:flex;flex-wrap:wrap;gap:8px;margin:0 0 12px}
.chip{font-size:13px;font-weight:600;padding:3px 10px;border-radius:999px;background:var(--box2);color:var(--ink2)}
.cmd{display:flex;align-items:center;gap:10px;margin-top:14px;font-size:14px;color:var(--ink2)}
code{font:600 14px "Cascadia Mono",Consolas,ui-monospace,monospace;background:var(--accent);color:var(--on-accent);padding:4px 10px;border-radius:999px}
.todo{display:grid;grid-template-columns:36px 1fr;gap:4px 14px}
.num{width:36px;height:36px;border-radius:50%;background:var(--box2);display:flex;align-items:center;justify-content:center;font-weight:700}
.step{background:var(--box2);border-radius:14px;padding:12px 14px;margin:2px 0 10px}
.step b{display:block;font-size:12px;letter-spacing:.06em;text-transform:uppercase;color:var(--accent);margin-bottom:2px}
.halt{border:1.5px solid var(--bad);color:var(--bad);border-radius:16px;padding:14px 18px;margin-top:24px;font-weight:600}
.tax{text-align:left}.tax .big{font-size:clamp(44px,7vw,64px);font-weight:600;letter-spacing:-.04em;line-height:1;color:var(--accent)}
.tax .sub{color:var(--ink2);margin:6px 0 14px}
.rows{list-style:none;margin:0;padding:0}.rows li{display:flex;gap:12px;padding:9px 0;border-top:1px solid var(--line)}
.rows li span:first-child{min-width:92px;font-weight:600;font-variant-numeric:tabular-nums}
details summary{cursor:pointer;list-style:none;font-weight:600}details summary::-webkit-details-marker{display:none}
details summary::after{content:"Show";float:right;font-size:13px;color:var(--ink3);font-weight:500}
details[open] summary::after{content:"Hide"}
details ul{list-style:none;margin:12px 0 0;padding:0}details li{padding:7px 0;border-top:1px solid var(--line);color:var(--ink2)}
.more{color:var(--ink3);font-size:14px}a{color:var(--accent)}
.tip{position:relative;display:inline-flex;align-items:center;justify-content:center;width:19px;height:19px;border-radius:50%;
border:1.5px solid var(--ink3);color:var(--ink2);font:italic 700 11px/1 Georgia,serif;cursor:help;vertical-align:middle;flex:none}
.tip:hover,.tip:focus{border-color:var(--accent);color:var(--accent);outline:none}
.tipbox{position:absolute;top:calc(100% + 10px);left:-12px;width:min(300px,80vw);padding:12px 14px;border-radius:14px;
background:var(--ink);color:var(--bg);font:500 14px/1.45 system-ui,sans-serif;text-transform:none;letter-spacing:0;
opacity:0;pointer-events:none;transform:translateY(-4px);transition:opacity .2s ease,transform .2s ease;z-index:5}
.tip:hover .tipbox,.tip:focus .tipbox{opacity:1;transform:none}
body.embed{background:transparent}body.embed .top{display:none}body.embed main{max-width:none;padding:8px 0 40px}
"""


def _tip(key: str) -> str:
    from almond.glossary import GLOSSARY

    text = e(GLOSSARY[key])
    return f"<span class=tip tabindex=0 role=note aria-label='{text}'>i<span class=tipbox>{text}</span></span>"


def _day(iso: Optional[str]) -> str:
    if not iso:
        return ""
    d = date.fromisoformat(iso[:10])
    return f"{d:%a} {d:%b} {d.day}"


def render_html(*, title: str, intro: str, halted: Optional[str], pending: list[dict], todos: list[dict], more: int,
                handled: list[str], avoided: float, waiting: float, ics: list[str],
                breakdown: Optional[list[str]] = None, done_summary: str = "") -> str:
    h = ["<!doctype html>", "<html lang=en><head><meta charset=utf-8>",
         "<meta name=viewport content='width=device-width,initial-scale=1'>",
         f"<title>{e(title)}</title><style>{_CSS}</style></head><body><main>",
         f"<div class=top><span class=logo>{_LOGO}</span><span class=brand>Almond</span></div>",
         f"<h1>{e(title)}</h1>", f"<p class=intro>{e(intro)}</p>"]
    if halted:
        h.append(f"<div class=halt>I stopped early: {e(halted)}. Nothing else was changed after that point.</div>")
    if pending:
        h.append(f"<section><h2>Ready for a yes <span class=count>{len(pending)}</span>{_tip('yes')}</h2>")
        for a in pending:
            p = a["payload"]
            to = f" to {p['payee_name']}" if p.get("payee_name") else ""
            what = (f"Pay ${float(p['amount']):.2f}{to}" if a["kind"] == "payment"
                    else f"Switch {str(p['vendor']).title()} to {p['plan']}")
            ref = f"<div class=chips><span class=chip>ref {e(str(p['reference']))}</span></div>" if p.get("reference") else ""
            h.append(f"<div class='box yes'><h3>{e(what)}</h3>{ref}<p class=why>{e(a['reason'])}.</p>"
                     f"<div class=cmd>Say yes with <code>almond approve {e(a['id'])}</code></div></div>")
        h.append("</section>")
    if todos:
        h.append(f"<section><h2>Your to-dos <span class=count>{len(todos)}</span>{_tip('todo')}</h2>")
        for i, r in enumerate(todos, start=1):
            chips = [f"about {e(str(r.get('minutes') or 5))} min"] + ([f"by {e(_day(r['due']))}"] if r.get("due") else [])
            h.append(f"<div class='box todo'><span class=num>{i}</span><div><h3>{e(str(r['title']))}</h3>"
                     "<div class=chips>" + "".join(f"<span class=chip>{c}</span>" for c in chips) + "</div>"
                     f"<div class=step><b>First step</b>{e(str(r.get('first_step') or 'Open it and have a look'))}</div>"
                     f"<p class=why>{e(str(r.get('why') or ''))}</p></div></div>")
        if more:
            h.append(f"<p class=more>{more} more can wait; they're in out/review.json.</p>")
        h.append("</section>")
    h.append(f"<section><h2>ADHD tax avoided {_tip('adhd_tax')}</h2><div class='box tax'>"
             f"<div class=big>${avoided:,.2f}</div><p class=sub>this time"
             + (f", plus ${waiting:,.2f} once you say yes." if waiting else ".") + "</p>")
    if breakdown:
        rows = []
        for x in breakdown:
            amount, _, text = x.partition(": ")
            rows.append(f"<li><span>{e(amount)}</span><span>{e(text)}</span></li>")
        h.append("<ul class=rows>" + "".join(rows) + "</ul>")
    h.append("</div></section>")
    if handled:
        summary = done_summary or f"{len(handled)} things done"
        h.append(f"<section><h2>What I handled {_tip('done')}</h2><div class=box><details><summary>{e(summary)}. Nothing for you to do.</summary><ul>"
                 + "".join(f"<li>{e(x)}</li>" for x in handled) + "</ul>")
        if ics:
            h.append("<p class=more>Calendar files: " + ", ".join(f"<a href='calendar/{e(n)}'>{e(n)}</a>" for n in ics) + "</p>")
        h.append("</details></div></section>")
    h.append("</main></body></html>")
    return "\n".join(h)

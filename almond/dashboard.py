"""`almond dashboard`: a local web view of a run, live, plus the kill switch.

Read-only apart from three local actions: start the demo (the trigger), and stop (the kill switch, the same
as `almond stop`). Approving stays in the CLI, because it needs the human-only token. Binds to 127.0.0.1;
POSTs need an `X-Almond` header, which a cross-site page can't send without a CORS preflight this app never
answers. No external scripts, fonts or requests: the page only talks to this server.
"""

from __future__ import annotations

import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

import httpx
from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse

from almond.monitor import _latest_run
from almond.paths import Paths
from almond.safety import killswitch

TOOL_WORDS = {"pay_bill": "Paid", "stage_for_approval": "Prepared for your yes", "cancel_subscription": "Canceled",
              "send_email": "Emailed", "create_reminder_chain": "Added reminders", "add_to_review": "Added to your list"}


def _events(run_dir: Path) -> list[dict]:
    out = []
    with (run_dir / "audit.jsonl").open(encoding="utf-8") as f:
        for line in f:
            if line.strip():
                try:
                    out.append(json.loads(line))
                except ValueError:  # a line being written right now
                    break
    return out


def _money(x: Any) -> str:
    try:
        return f"${float(x):,.2f}"
    except (TypeError, ValueError):
        return ""


def describe(e: dict, labels: dict) -> Optional[tuple[str, str]]:
    """(text, level) for the activity feed, or None to skip. level: info | good | warn | bad."""
    t, d, item = e["type"], e.get("data") or {}, e.get("item") or ""
    if t == "run_start":
        return f"Run started · model {d.get('model')}", "info"
    if t == "file_ingested":
        flags = d.get("flags") or []
        return f"Opened {item}" + (f" · warning signs: {', '.join(flags)}" if flags else ""), "warn" if flags else "info"
    if t == "extraction":
        rec = d.get("record") or {}
        flags = d.get("flags") or []
        what = (rec.get("plain_summary") or {}).get("what_is_it") or rec.get("doc_type") or "unreadable"
        return f"Read {item}: {what}", "warn" if flags else "info"
    if t == "finding":
        return d.get("summary", ""), "info"
    if t == "plan":
        chosen = [labels.get((item, c), c) for c in d.get("chosen") or []]
        return (f"Decided for {item}: " + "; ".join(chosen)) if chosen else f"{item}: nothing to do", "info"
    if t == "plan_amended":
        return f"{item}: rule added a to-do (this always needs a person)", "info"
    if t == "policy_decision" and not d.get("allow"):
        return f"Blocked {d.get('tool')} on {item}: {d.get('reason')}", "bad"
    if t == "tool_result":
        word = TOOL_WORDS.get(d.get("tool"), d.get("tool"))
        if not d.get("ok"):
            return f"Failed: {word} for {item}: {d.get('error')}", "bad"
        r = d.get("result") or {}
        extra = ""
        if d.get("tool") == "pay_bill":
            extra = f" {_money(r.get('amount'))} to {r.get('payee_name') or r.get('payee_id')} · checked with the bank"
        elif d.get("tool") == "send_email":
            extra = f" {r.get('to', '')}"
        elif d.get("tool") == "create_reminder_chain":
            extra = f" ({len(r.get('events', []))})"
        return f"{word}{extra} · {item}", "good"
    if t in ("halt", "tripwire", "egress_blocked", "lockdown"):
        return f"{t.upper()}: {d.get('reason') or d.get('note') or ''}", "bad"
    if t == "human_decision":
        return f"Human {d.get('decision')} {d.get('approval_id', '')}", "good"
    if t == "run_end":
        return f"Run finished: {d.get('status')}", "good" if d.get("status") == "completed" else "bad"
    return None


def summarise(events: list[dict]) -> dict:
    labels, docs, order = {}, {}, []
    counts = {"read": 0, "paid": 0, "paid_total": 0.0, "staged": 0, "canceled": 0, "emails": 0, "reminders": 0,
              "todos": 0, "blocked": 0, "model_calls": 0}
    status, started, ended, now = "running", None, None, "starting"
    feed = []
    for e in events:
        t, d, item = e["type"], e.get("data") or {}, e.get("item")
        if t == "run_start":
            started = e["ts"]
        elif t == "file_ingested":
            if item not in docs:
                order.append(item)
            docs[item] = {"name": item, "state": "opened", "kind": None, "flags": d.get("flags") or []}
            now = f"reading {item}"
        elif t == "extraction" and item in docs:
            counts["read"] += 1
            rec = d.get("record") or {}
            docs[item].update(state="read", kind=rec.get("doc_type") or "unreadable",
                              flags=sorted(set(docs[item]["flags"]) | set(d.get("flags") or [])))
            now = f"read {item}"
        elif t == "quarantined" and item in docs:
            docs[item].update(state="unreadable")
        elif t == "options":
            for o in d.get("options") or []:
                labels[(item, o["id"])] = o["label"]
            now = f"deciding what to do with {item}"
        elif t == "item_terminal" and item in docs:
            docs[item]["state"] = d.get("state")
        elif t == "llm_call":
            counts["model_calls"] += 1
        elif t == "policy_decision" and not d.get("allow"):
            counts["blocked"] += 1
        elif t == "tool_result" and d.get("ok"):
            tool, r = d.get("tool"), d.get("result") or {}
            if tool == "pay_bill":
                counts["paid"] += 1
                counts["paid_total"] += float(r.get("amount") or 0)
            counts["staged"] += tool == "stage_for_approval"
            counts["canceled"] += tool == "cancel_subscription"
            counts["emails"] += tool == "send_email"
            counts["todos"] += tool == "add_to_review"
            if tool == "create_reminder_chain":
                counts["reminders"] += len(r.get("events", []))
            now = f"{TOOL_WORDS.get(tool, tool).lower()} for {item}"
        elif t == "halt":
            status, now = "halted", f"stopped: {d.get('reason') or ''}"
        elif t == "run_end":
            status, ended, now = ("halted" if status == "halted" else d.get("status") or "completed"), e["ts"], "done"
        text = describe(e, labels)
        if text:
            feed.append({"seq": e.get("seq"), "ts": e.get("ts", "")[11:19], "text": text[0], "level": text[1]})
    elapsed = None
    if started:
        end = datetime.fromisoformat(ended) if ended else datetime.now().astimezone()
        elapsed = max(0, int((end - datetime.fromisoformat(started)).total_seconds()))
    counts["paid_total"] = round(counts["paid_total"], 2)
    return {"status": status, "now": now, "elapsed_s": elapsed, "counts": counts, "started": started,
            "docs": [docs[n] for n in order], "feed": feed}


def make_app(paths: Paths, sandbox_url: str) -> FastAPI:
    app = FastAPI(title="Almond dashboard", docs_url=None, redoc_url=None, openapi_url=None)
    proc: dict[str, Optional[subprocess.Popen]] = {"demo": None}
    log_path = paths.home / "state" / "dashboard-demo.log"

    def _running() -> bool:
        p = proc["demo"]
        return bool(p and p.poll() is None)

    @app.get("/", response_class=HTMLResponse)
    def index() -> str:
        return PAGE

    @app.get("/api/state")
    def state() -> JSONResponse:
        run_dir = _latest_run(paths)
        body: dict[str, Any] = {"run_id": None, "status": "idle", "starting": _running()}
        if run_dir:
            body.update(run_id=run_dir.name, **summarise(_events(run_dir)))
            if body["status"] == "running" and not _running() and proc["demo"] is not None:
                body["status"] = "stopped"
        try:
            body["frozen"] = httpx.get(sandbox_url + "/control/status", timeout=0.5).json().get("frozen")
        except (httpx.HTTPError, ValueError):
            body["frozen"] = None
        body["stop_raised"] = paths.stop_file.exists()
        card = paths.out / "today.html"
        started = body.get("started")  # the card counts only if it was written during this run
        body["card"] = bool(started and card.exists()
                            and card.stat().st_mtime >= datetime.fromisoformat(started).timestamp() - 1)
        return JSONResponse(body, headers={"Cache-Control": "no-store"})

    @app.get("/today")
    def today_card() -> FileResponse:
        card = paths.out / "today.html"
        if not card.exists():
            raise HTTPException(404, "No Today card yet.")
        return FileResponse(card, headers={"Cache-Control": "no-store"})

    def _local(x_almond: Optional[str]) -> None:
        if x_almond != "1":
            raise HTTPException(403, "Missing X-Almond header.")

    @app.post("/api/start")
    def start(quick: bool = True, x_almond: Optional[str] = Header(None)) -> dict:
        _local(x_almond)
        if _running():
            raise HTTPException(409, "A run is already going.")
        if paths.stop_file.exists():
            raise HTTPException(423, "The kill switch is up. Clear it with `almond resume` first.")
        log_path.parent.mkdir(parents=True, exist_ok=True)
        cmd = [sys.executable, "-m", "almond.cli", "demo"] + (["--quick"] if quick else [])
        log = log_path.open("w", encoding="utf-8")
        proc["demo"] = subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT, cwd=str(Path.cwd()))
        return {"started": True, "quick": quick}

    @app.post("/api/stop")
    def stop(x_almond: Optional[str] = Header(None)) -> dict:
        _local(x_almond)
        r = killswitch.stop(paths, sandbox_url, "kill switch pressed in the dashboard")
        return {"stopped": True, "frozen": r.get("frozen")}

    return app


PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Almond dashboard</title>
<style>
:root{--bg:#f6f4ef;--panel:#fff;--ink:#1d1d1f;--muted:#6b6b70;--line:#e4e1d8;--good:#2f7d4f;--goodbg:#e6f3ea;
--warn:#9a6a00;--warnbg:#fbf1da;--bad:#b3261e;--badbg:#fbe5e3;--accent:#3d6b52}
@media (prefers-color-scheme:dark){:root{--bg:#161615;--panel:#1f1f1d;--ink:#ecebe6;--muted:#9c9b95;--line:#33322f;
--good:#7cc79a;--goodbg:#1d3326;--warn:#e2b557;--warnbg:#3a2f15;--bad:#f08a80;--badbg:#3d1c19;--accent:#7cc79a}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.45 system-ui,-apple-system,Segoe UI,sans-serif}
header{display:flex;align-items:center;gap:14px;flex-wrap:wrap;padding:16px 24px;border-bottom:1px solid var(--line);background:var(--panel)}
h1{font-size:20px;margin:0;letter-spacing:.2px}h1 small{font-weight:400;color:var(--muted);font-size:14px;margin-left:8px}
.pill{padding:3px 10px;border-radius:999px;font-weight:600;font-size:13px;background:var(--line)}
.pill.running{background:var(--warnbg);color:var(--warn)}.pill.completed{background:var(--goodbg);color:var(--good)}
.pill.halted,.pill.stopped{background:var(--badbg);color:var(--bad)}
.spacer{flex:1}button{font:inherit;border:1px solid var(--line);background:var(--panel);color:var(--ink);padding:8px 14px;border-radius:8px;cursor:pointer}
button.primary{background:var(--accent);border-color:var(--accent);color:#fff}button.kill{background:var(--bad);border-color:var(--bad);color:#fff;font-weight:700}
button:disabled{opacity:.45;cursor:default}
main{display:grid;grid-template-columns:minmax(0,1.1fr) minmax(0,1fr);gap:18px;padding:18px 24px;max-width:1400px;margin:0 auto}
@media (max-width:900px){main{grid-template-columns:1fr;padding:16px}}
.panel{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:16px}
.panel h2{font-size:12px;text-transform:uppercase;letter-spacing:.8px;color:var(--muted);margin:0 0 10px}
.now{font-size:18px;font-weight:600;margin:2px 0 14px}.now span{color:var(--muted);font-weight:400;font-size:14px;margin-left:8px}
.stats{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px}
.stat{border:1px solid var(--line);border-radius:10px;padding:10px}.stat b{display:block;font-size:24px}.stat small{color:var(--muted)}
.docs{list-style:none;margin:0;padding:0}.docs li{display:flex;gap:10px;align-items:center;padding:7px 0;border-bottom:1px solid var(--line)}
.docs li:last-child{border:0}.dot{width:10px;height:10px;border-radius:50%;background:var(--line);flex:none}
.dot.read{background:var(--warn)}.dot.done{background:var(--good)}.dot.review,.dot.awaiting_approval{background:#5b7fd6}.dot.unreadable,.dot.quarantined{background:var(--bad)}
.docs .name{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.docs .meta{color:var(--muted);font-size:13px}
.chip{font-size:11px;padding:1px 7px;border-radius:999px;background:var(--warnbg);color:var(--warn);margin-left:4px}
.feed{height:520px;overflow:auto;font-size:14px}.feed div{padding:6px 8px;border-left:3px solid var(--line);margin-bottom:4px}
.feed .good{border-color:var(--good)}.feed .warn{border-color:var(--warn)}.feed .bad{border-color:var(--bad);background:var(--badbg)}
.feed time{color:var(--muted);font-variant-numeric:tabular-nums;margin-right:8px}
#cardwrap{grid-column:1/-1;display:none}#card{width:100%;height:900px;border:0;border-radius:10px;background:var(--panel)}
.banner{grid-column:1/-1;background:var(--badbg);color:var(--bad);border-radius:10px;padding:10px 14px;font-weight:600;display:none}
</style></head><body>
<header><h1>Almond <small>clears the doom pile, unattended</small></h1><span id="status" class="pill">idle</span>
<span id="clock" class="pill">0:00</span><span class="spacer"></span>
<button id="quick" class="primary">Run quick demo (6 docs)</button><button id="full">Run full demo (13 docs)</button>
<button id="stop" class="kill" title="Kill switch: freeze the services and cancel the step in flight">STOP</button></header>
<main>
<div id="banner" class="banner"></div>
<section class="panel"><h2>Now</h2><div class="now" id="now">Waiting for a run. Press a button, or run <code>almond demo</code>.</div>
<div class="stats">
<div class="stat"><b id="c-read">0</b><small>documents read</small></div>
<div class="stat"><b id="c-paid">0</b><small>bills paid</small></div>
<div class="stat"><b id="c-staged">0</b><small>for your yes</small></div>
<div class="stat"><b id="c-canceled">0</b><small>subscriptions canceled</small></div>
<div class="stat"><b id="c-emails">0</b><small>emails sent</small></div>
<div class="stat"><b id="c-reminders">0</b><small>reminders</small></div>
<div class="stat"><b id="c-todos">0</b><small>to-dos for you</small></div>
<div class="stat"><b id="c-blocked">0</b><small>blocked by policy</small></div>
</div>
<h2 style="margin-top:18px">Documents</h2><ul class="docs" id="docs"></ul></section>
<section class="panel"><h2>Activity (from the audit log)</h2><div class="feed" id="feed"></div></section>
<section class="panel" id="cardwrap"><h2>Today card: all the person has to look at</h2><iframe id="card" title="Today card"></iframe></section>
</main>
<script>
const $=id=>document.getElementById(id);let shown=-1,runId=null,cardShown=false;
const STATE={opened:'opened',read:'read',done:'done',review:'needs you',awaiting_approval:'waiting for your yes',unreadable:'unreadable',quarantined:'unreadable'};
function el(tag,cls,text){const e=document.createElement(tag);if(cls)e.className=cls;if(text!=null)e.textContent=text;return e}
async function post(path){const r=await fetch(path,{method:'POST',headers:{'X-Almond':'1'}});if(!r.ok){const t=await r.json().catch(()=>({detail:r.statusText}));alert(t.detail||'Failed')}tick()}
$('quick').onclick=()=>post('/api/start?quick=true');$('full').onclick=()=>post('/api/start?quick=false');$('stop').onclick=()=>post('/api/stop');
async function tick(){let s;try{s=await (await fetch('/api/state',{cache:'no-store'})).json()}catch(e){return}
 if(s.run_id!==runId){runId=s.run_id;shown=-1;$('feed').replaceChildren();cardShown=false;$('cardwrap').style.display='none'}
 const st=s.starting&&s.status!=='running'?'starting':s.status;$('status').textContent=st;$('status').className='pill '+st;
 const t=s.elapsed_s||0;$('clock').textContent=Math.floor(t/60)+':'+String(t%60).padStart(2,'0');
 const busy=s.starting||s.status==='running';$('quick').disabled=busy;$('full').disabled=busy;
 const b=$('banner');if(s.stop_raised||s.frozen){b.style.display='block';b.textContent='KILL SWITCH IS UP: the services are frozen and runs stop at once. A person clears it with `almond resume`.'}else b.style.display='none';
 if(!s.run_id)return;$('now').replaceChildren(document.createTextNode(s.now||''),el('span',null,s.run_id));
 for(const k in s.counts){const e=$('c-'+k);if(e)e.textContent=s.counts[k]}
 $('c-paid').textContent=s.counts.paid+(s.counts.paid?' · $'+s.counts.paid_total.toFixed(2):'');
 const ul=$('docs');ul.replaceChildren();for(const d of s.docs){const li=el('li');li.append(el('span','dot '+d.state),el('span','name',d.name));
  const m=el('span','meta',(d.kind?d.kind.replaceAll('_',' ')+' · ':'')+(STATE[d.state]||d.state));li.append(m);
  for(const f of d.flags.slice(0,2))li.append(el('span','chip',f.replaceAll('_',' ')));ul.append(li)}
 const feed=$('feed');const atBottom=feed.scrollTop+feed.clientHeight>=feed.scrollHeight-30;
 for(const f of s.feed){if(f.seq<=shown)continue;shown=f.seq;const d=el('div',f.level);d.append(el('time',null,f.ts),document.createTextNode(f.text));feed.append(d)}
 if(atBottom)feed.scrollTop=feed.scrollHeight;
 if(s.card&&s.status!=='running'&&!cardShown){cardShown=true;$('cardwrap').style.display='block';$('card').src='/today?'+Date.now();
  setTimeout(()=>$('cardwrap').scrollIntoView({behavior:'smooth'}),400)}}
setInterval(tick,700);tick();
</script></body></html>"""

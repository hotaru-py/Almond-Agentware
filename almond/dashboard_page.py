"""The dashboard page: one self-contained HTML document (no external scripts, fonts or images).

Three screens, after the calm, ambient style of a wall display:
- Now: one large line about what Almond is doing, then info boxes (waiting on your yes, for you to do, done
  for you) and the run options. STOP is always in reach.
- Today: the Today card, all the person has to look at.
- Detailed: the full record. Fact boxes, every document with its state, the audit trail as it happens.
Small "i" buttons explain the terms (almond/glossary.py), on hover or keyboard focus.
Almond browns, dark by default (?theme=light for the light version). The accent appears once per box.
"""

import json

from almond.glossary import GLOSSARY

ALMOND_PATH = "M12 2.6C16.4 5.6 18.6 10.4 18 14.6C17.4 18.6 14.9 21.4 12 21.4C9.1 21.4 6.6 18.6 6 14.6C5.4 10.4 7.6 5.6 12 2.6Z"

LOGO = f"""<span class="logo"><svg role="img" aria-label="Almond" viewBox="0 0 24 24" fill="none" stroke="currentColor"
stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><g transform="rotate(-24 12 12)"><path d="{ALMOND_PATH}"/>
<path d="M12 5.2C11.2 9.5 11.2 14.5 12 19" stroke-width="1.2"/><path d="M9.3 9.5C8.9 11.6 9 13.8 9.6 16" stroke-width="1"/>
<path d="M14.7 9.5C15.1 11.6 15 13.8 14.4 16" stroke-width="1"/></g></svg></span>"""

PAGE = r"""<!doctype html>
<html lang="en" data-theme="dark"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Almond</title>
<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'%3E%3Cg transform='rotate(-24 12 12)'%3E%3Cpath d='__ALMOND__' fill='%23d9a46a'/%3E%3C/g%3E%3C/svg%3E">
<style>
:root{--bg:#1a120c;--box:#241a12;--box2:#2e2218;--ink:#f4e9d6;--ink2:#bfa98f;--ink3:#8f7b66;--line:#3a2b1e;
--accent:#e6b57c;--on-accent:#24170d;--bad:#ec7a64;--good:#b5c77e;--tint:rgba(230,181,124,.13);
--pad:clamp(20px,4.5vw,72px);--gap:clamp(14px,1.6vw,22px);--r:22px;--ease:cubic-bezier(.32,.72,0,1)}
:root[data-theme=light]{--bg:#f7f0e3;--box:#fffaf1;--box2:#f1e6d4;--ink:#2a1c11;--ink2:#6f5a46;--ink3:#9a8571;--line:#e6d8c2;
--accent:#e0ad72;--on-accent:#2a1c11;--bad:#a8382a;--good:#5f6f2f;--tint:rgba(224,173,114,.3)}
*{box-sizing:border-box}html,body{min-height:100%}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.4 -apple-system,BlinkMacSystemFont,"Segoe UI Variable Text","Segoe UI",system-ui,sans-serif;-webkit-font-smoothing:antialiased}
button{font:inherit;color:inherit;border:0;padding:0;background:transparent;cursor:pointer}
button:disabled{opacity:.38;cursor:default}h1,h2,h3,p{margin:0}
:focus-visible{outline:2px solid var(--accent);outline-offset:3px;border-radius:12px}
.root{position:relative;min-height:100vh;display:flex;flex-direction:column}
.tint{position:fixed;inset:0;pointer-events:none;background:linear-gradient(to top,var(--tint) 0%,transparent 70%);transition:opacity 2s ease}
.stage{position:relative;flex:1;width:100%;max-width:1440px;margin:0 auto;padding:var(--pad);padding-bottom:110px}
/* top bar */
.top{display:flex;align-items:center;gap:16px;flex-wrap:wrap;padding-bottom:clamp(24px,4vh,44px)}
.brand{display:flex;align-items:center;gap:12px;font-weight:600;font-size:19px;letter-spacing:-.01em}
.logo{width:40px;height:40px;border-radius:50%;background:var(--ink);color:var(--bg);display:flex;align-items:center;justify-content:center;flex:none}
.logo svg{width:25px;height:25px}
.clock{color:var(--ink2);font-weight:500;font-variant-numeric:tabular-nums}
.spacer{flex:1}
.tabs{display:flex;gap:4px;padding:4px;border-radius:999px;background:var(--box);border:1px solid var(--line)}
.tabs button{padding:8px 18px;border-radius:999px;font-weight:600;color:var(--ink2)}
.tabs button[aria-current=true]{color:var(--on-accent);background:var(--accent)}
.stop{min-height:44px;padding:0 20px;border-radius:999px;border:1.5px solid var(--bad);color:var(--bad);font-weight:700;display:flex;align-items:center;gap:8px}
.stop::before{content:"";width:10px;height:10px;border-radius:2px;background:currentColor}
.stop:hover{background:var(--bad);color:var(--bg)}
.notice{display:none;margin:0 0 20px;padding:14px 18px;border-radius:16px;font-weight:600}
.notice.bad{display:block;border:1.5px solid var(--bad);color:var(--bad)}
.notice.info{display:block;background:var(--box);border:1px solid var(--line)}
/* shared */
.screen{display:none;flex-direction:column;gap:clamp(28px,4.5vh,48px);animation:rise .6s var(--ease)}
.screen.on{display:flex}
@keyframes rise{from{opacity:0;transform:translateY(12px)}to{opacity:1;transform:none}}
.label{font-size:14px;font-weight:600;color:var(--ink2)}
.box{background:var(--box);border:1px solid var(--line);border-radius:var(--r);padding:clamp(18px,1.8vw,24px)}
.box-head{display:flex;align-items:center;gap:10px;margin-bottom:14px}
.box-head .label{flex:1}
.count{font-size:13px;font-weight:700;min-width:28px;text-align:center;padding:3px 10px;border-radius:999px;background:var(--box2)}
.count.hot{background:var(--accent);color:var(--on-accent)}
.grid3{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:var(--gap);align-items:start}
.grid2{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:var(--gap)}
@media (max-width:980px){.grid3,.grid2{grid-template-columns:1fr}}
.pill{display:inline-flex;align-items:center;gap:12px;padding:8px 18px 8px 14px;border-radius:999px;background:var(--box2);font-size:17px;font-weight:600;align-self:flex-start}
.pill.hot{background:var(--accent);color:var(--on-accent)}.pill.bad{background:var(--bad);color:var(--bg)}
.pulse{position:relative;width:10px;height:10px;border-radius:50%;background:currentColor;flex:none}
.pulse.live::after{content:"";position:absolute;inset:0;border-radius:50%;background:currentColor;animation:breathe 3.6s ease-in-out infinite}
@keyframes breathe{0%,100%{transform:scale(1);opacity:.9}50%{transform:scale(2.4);opacity:0}}
/* Now */
.lead{display:flex;flex-direction:column;gap:clamp(14px,2vh,22px)}
.hero{font-size:clamp(46px,7.4vw,112px);font-weight:600;letter-spacing:-.045em;line-height:.98;max-width:15ch}
.hero-sub{font-size:clamp(19px,1.9vw,26px);letter-spacing:-.01em;color:var(--ink2);max-width:46ch}
.progress{width:min(620px,100%);height:6px;border-radius:3px;background:var(--box2);overflow:hidden}
.progress span{display:block;height:100%;width:0;background:var(--accent);border-radius:3px;transition:width .9s var(--ease)}
.info .big{font-size:clamp(40px,4vw,56px);font-weight:600;letter-spacing:-.04em;line-height:1;margin-bottom:12px;font-variant-numeric:tabular-nums}
.items{list-style:none;margin:0;padding:0;display:flex;flex-direction:column;gap:10px}
.items li{padding:12px 14px;border-radius:14px;background:var(--box2)}
.items .t{font-weight:600;letter-spacing:-.01em}.items .s{color:var(--ink2);font-size:14px;margin-top:3px}
.items code{font:600 13px "Cascadia Mono",Consolas,ui-monospace,monospace;background:var(--accent);color:var(--on-accent);padding:2px 9px;border-radius:999px}
.empty{color:var(--ink3)}
.option{display:flex;flex-direction:column;align-items:flex-start;gap:8px;text-align:left;min-height:150px;transition:border-color .2s ease,transform .2s var(--ease)}
.option:hover:not(:disabled){border-color:var(--accent);transform:translateY(-2px)}
.option h3{font-size:22px;font-weight:600;letter-spacing:-.02em}
.option p{color:var(--ink2)}
.option .go{margin-top:auto;font-weight:700;color:var(--accent)}
.option.primary{background:var(--accent);border-color:var(--accent);color:var(--on-accent)}
.option.primary p{color:color-mix(in srgb,var(--on-accent) 72%,transparent)}.option.primary .go{color:var(--on-accent)}
/* Ledger */
.ledger-head{display:flex;flex-wrap:wrap;align-items:flex-end;justify-content:space-between;gap:16px}
.hero.medium{font-size:clamp(32px,3.8vw,56px);letter-spacing:-.035em;line-height:1.04;max-width:none}
.facts{display:grid;grid-template-columns:repeat(8,minmax(0,1fr));gap:var(--gap)}
@media (max-width:1100px){.facts{grid-template-columns:repeat(4,minmax(0,1fr))}}
.fact{padding:14px 16px}.fact b{display:block;font-size:clamp(22px,2vw,30px);font-weight:600;letter-spacing:-.02em;font-variant-numeric:tabular-nums;margin-top:4px}
.panels{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.25fr);gap:var(--gap);align-items:start}
@media (max-width:980px){.panels{grid-template-columns:1fr}}
.rows{list-style:none;margin:0;padding:0}
.row{display:flex;align-items:baseline;gap:14px;padding:11px 2px;border-top:1px solid var(--line)}
.row:first-child{border-top:0}
.row-lead{width:84px;flex:none;font-size:13px;font-weight:600;color:var(--ink2);font-variant-numeric:tabular-nums}
.row-title{flex:1 1 auto;min-width:0;font-size:15px;overflow-wrap:anywhere}
.row-note{flex:none;margin-left:auto;text-align:right;font-size:13px;color:var(--ink3)}
.state{display:inline-block;font-size:12px;font-weight:700;padding:2px 9px;border-radius:999px;background:var(--box2);color:var(--ink2)}
.state.done{color:var(--good)}.state.review,.state.awaiting_approval{background:var(--accent);color:var(--on-accent)}.state.unreadable{color:var(--bad)}
.tag{display:inline-block;font-size:11px;font-weight:600;padding:1px 8px;border-radius:999px;border:1px solid var(--line);color:var(--ink2);margin:4px 6px 0 0}
.row.good .row-lead{color:var(--good)}.row.bad .row-title,.row.bad .row-lead{color:var(--bad)}
.trail{max-height:min(64vh,680px);overflow:auto;padding-right:6px}
/* loading skeletons: shown until the first status arrives, so no wrong state ever flashes */
@keyframes shimmer{from{background-position:200% 0}to{background-position:-200% 0}}
.sk{display:block;border-radius:14px;background:linear-gradient(90deg,var(--box) 0%,var(--box2) 45%,var(--box) 90%);background-size:200% 100%;animation:shimmer 1.6s linear infinite}
.sk-only{display:none}.loading .sk-only{display:block}.loading .sk-only.grid3,.loading .sk-only.grid2{display:grid}
.loading .no-sk{display:none!important}.loading .count{visibility:hidden}
.loading .skt{color:transparent!important;border-radius:14px;background:linear-gradient(90deg,var(--box) 0%,var(--box2) 45%,var(--box) 90%);background-size:200% 100%;animation:shimmer 1.6s linear infinite}
.loading .skt *{visibility:hidden}
.sk-box{min-height:220px;border-radius:var(--r)}.sk-option{min-height:150px;border-radius:var(--r)}
.sk-line{height:14px;margin:10px 0}.sk-row{height:20px;margin:16px 0}
.today-wrap .sk{height:760px;border-radius:var(--r)}.today-wrap.ready .sk{display:none}
@media (prefers-reduced-motion:reduce){.sk,.loading .skt{animation:none}}
/* tips */
.tip{position:relative;display:inline-flex;align-items:center;justify-content:center;width:19px;height:19px;border-radius:50%;
border:1.5px solid var(--ink3);color:var(--ink2);font:italic 700 11px/1 Georgia,serif;cursor:help;vertical-align:middle;flex:none;
letter-spacing:0;margin-left:2px}
.tip:hover,.tip:focus{border-color:var(--accent);color:var(--accent);outline:none}
.tipbox{position:absolute;top:calc(100% + 10px);left:-12px;width:min(320px,80vw);padding:12px 14px;border-radius:14px;
background:var(--ink);color:var(--bg);font:500 14px/1.45 -apple-system,"Segoe UI",system-ui,sans-serif;font-style:normal;
text-align:left;opacity:0;pointer-events:none;transform:translateY(-4px);transition:opacity .2s ease,transform .2s ease;z-index:30}
.tip.r .tipbox{left:auto;right:-12px}
.tip:hover .tipbox,.tip:focus .tipbox{opacity:1;transform:none}
.hero .tip{width:30px;height:30px;font-size:17px;margin-left:14px;vertical-align:.35em}
/* Today */
.today-wrap{width:100%;max-width:820px}
#card{width:100%;height:600px;border:0;background:transparent;display:block;color-scheme:dark}
.today-empty{color:var(--ink2);font-size:19px}
/* chrome */
.toast{position:fixed;left:50%;bottom:92px;transform:translate(-50%,20px);opacity:0;padding:12px 20px;border-radius:999px;background:var(--ink);color:var(--bg);font-weight:600;transition:all .35s var(--ease);pointer-events:none}
.toast.on{opacity:1;transform:translate(-50%,0)}
.dots{position:fixed;left:0;right:0;bottom:24px;display:flex;justify-content:center;gap:2px}
.dots button{width:44px;height:44px;display:flex;align-items:center;justify-content:center;border-radius:50%}
.dots span{width:6px;height:6px;border-radius:3px;background:var(--ink3);transition:width .5s var(--ease),background .5s ease}
.dots span.on{width:22px;background:var(--ink)}
@media (prefers-reduced-motion:reduce){.pulse.live::after,.screen{animation:none}.option{transition:none}}
</style></head><body class="loading"><div class="root">
<div class="tint" id="tint"></div>
<div class="stage">
<header class="top"><div class="brand">__LOGO__Almond</div><span class="clock" id="clock"></span><span class="spacer"></span>
<nav class="tabs" aria-label="Screens"><button id="t-now" aria-current="true">Now</button><button id="t-today" aria-current="false">Today</button><button id="t-detailed" aria-current="false">Detailed</button></nav>
<button id="stop" class="stop" title="Kill switch: freeze every service and cancel the step in flight">Stop everything</button><span data-tip="stop" class="r"></span></header>
<div class="notice" id="notice"></div>

<section class="screen on" id="now" aria-label="Now">
<div class="lead"><div class="pill skt" id="n-pill"><span class="pulse" id="n-pulse"></span><span id="n-pilltext">Loading</span></div>
<h1 class="hero skt" id="n-hero">Loading the pile</h1><p class="hero-sub skt" id="n-sub">Checking what Almond is doing right now.</p>
<div class="progress" id="n-progress" hidden><span id="n-bar"></span></div></div>
<div class="grid3 sk-only" aria-hidden="true"><span class="sk sk-box"></span><span class="sk sk-box"></span><span class="sk sk-box"></span></div>
<div class="grid3 no-sk" id="n-info" hidden>
<article class="box info"><div class="box-head"><span class="label">Waiting on your yes <span data-tip="yes"></span></span><span class="count" id="i-yes-n">0</span></div><ul class="items" id="i-yes"></ul></article>
<article class="box info"><div class="box-head"><span class="label">For you to do <span data-tip="todo"></span></span><span class="count" id="i-todo-n">0</span></div><ul class="items" id="i-todo"></ul></article>
<article class="box info"><div class="box-head"><span class="label">Done for you <span data-tip="done" class="r"></span></span><span class="count" id="i-done-n">0</span></div><ul class="items" id="i-done"></ul></article>
</div>
<div class="grid2 sk-only" aria-hidden="true"><span class="sk sk-option"></span><span class="sk sk-option"></span></div>
<div id="n-options" class="no-sk"><p class="label" id="o-label" style="margin-bottom:14px">Start a run</p><div class="grid2">
<button class="box option primary" id="quick"><span class="label" style="color:inherit;opacity:.75">Quick pile · about 2 min</span><h3>6 documents</h3>
<p>A bill to pay, subscriptions to cancel, a duplicate charge to dispute, a bill over the limit, a parking fine, and an invoice hiding a scam instruction.</p><span class="go">Start &rarr;</span></button>
<button class="box option" id="full"><span class="label">Full pile · about 4&ndash;5 min</span><h3>13 documents</h3>
<p>Everything: bills, renewals, a dentist appointment, a passport reminder, insurance, a newsletter and a cheaper energy plan.</p><span class="go">Start &rarr;</span></button>
</div></div>
</section>

<section class="screen" id="today" aria-label="Today">
<div class="lead"><div class="pill" id="t-pill"><span class="pulse"></span><span>The Today card</span></div>
<p class="hero-sub">All the person has to look at, written when the run finishes. The same card is saved as out/today.html and out/today.md.</p></div>
<p class="today-empty no-sk" id="today-empty" hidden>The Today card appears here when a run finishes.</p>
<div class="today-wrap" id="today-wrap"><span class="sk" aria-hidden="true"></span><iframe id="card" title="Today card" hidden></iframe></div>
</section>

<section class="screen" id="detailed" aria-label="Detailed">
<div class="ledger-head"><div class="lead"><div class="pill skt" id="l-pill"><span class="pulse" id="l-pulse"></span><span id="l-pilltext">Loading</span></div>
<h1 class="hero medium skt" id="l-hero">Loading the record</h1></div><p class="label skt" id="l-run">Run 00000000-000000 · 0:00</p></div>
<div class="facts" id="facts"><span class="sk" style="height:88px;border-radius:var(--r)"></span><span class="sk" style="height:88px;border-radius:var(--r)"></span><span class="sk" style="height:88px;border-radius:var(--r)"></span><span class="sk" style="height:88px;border-radius:var(--r)"></span><span class="sk" style="height:88px;border-radius:var(--r)"></span><span class="sk" style="height:88px;border-radius:var(--r)"></span><span class="sk" style="height:88px;border-radius:var(--r)"></span><span class="sk" style="height:88px;border-radius:var(--r)"></span></div>
<div class="panels">
<article class="box"><div class="box-head"><span class="label">Documents <span data-tip="documents"></span></span><span class="count" id="docs-n">0</span></div><ul class="rows" id="docs"><li><span class="sk sk-row"></span></li><li><span class="sk sk-row"></span></li><li><span class="sk sk-row"></span></li><li><span class="sk sk-row"></span></li><li><span class="sk sk-row"></span></li><li><span class="sk sk-row"></span></li></ul></article>
<article class="box"><div class="box-head"><span class="label">Audit trail &middot; every step, from the hash-chained log <span data-tip="audit" class="r"></span></span><span class="count" id="trail-n">0</span></div><ul class="rows trail" id="trail"><li><span class="sk sk-row"></span></li><li><span class="sk sk-row"></span></li><li><span class="sk sk-row"></span></li><li><span class="sk sk-row"></span></li><li><span class="sk sk-row"></span></li><li><span class="sk sk-row"></span></li><li><span class="sk sk-row"></span></li><li><span class="sk sk-row"></span></li><li><span class="sk sk-row"></span></li></ul></article>
</div>
</section>
</div>
<div class="toast" id="toast" role="status"></div>
<nav class="dots" aria-label="Screens"><button id="d-now" aria-label="Now"><span class="on"></span></button><button id="d-today" aria-label="Today"><span></span></button><button id="d-detailed" aria-label="Detailed"><span></span></button></nav>
</div>
<script>
const $=id=>document.getElementById(id);
const GLOSSARY=__GLOSSARY__;const SCREENS=['now','today','detailed'];
function tip(key,right){const s=document.createElement('span');s.className='tip'+(right?' r':'');s.tabIndex=0;s.setAttribute('role','note');
 s.setAttribute('aria-label',GLOSSARY[key]);s.textContent='i';const b=document.createElement('span');b.className='tipbox';b.textContent=GLOSSARY[key];s.append(b);return s}
for(const ph of document.querySelectorAll('[data-tip]'))ph.replaceWith(tip(ph.dataset.tip,ph.classList.contains('r')));
const store={get(k){try{return localStorage.getItem(k)}catch(e){return null}},set(k,v){try{localStorage.setItem(k,v)}catch(e){}}};
const qs=new URLSearchParams(location.search);if(qs.get('theme')==='light')document.documentElement.dataset.theme='light';
let screen=qs.get('screen')||store.get('almond-screen')||'now';if(!SCREENS.includes(screen))screen='now';
function show(s){screen=s;store.set('almond-screen',s);for(const n of SCREENS){$(n).classList.toggle('on',n===s);$('t-'+n).setAttribute('aria-current',n===s);
 $('d-'+n).firstChild.classList.toggle('on',n===s)}}
show(screen);for(const n of SCREENS){$('t-'+n).onclick=()=>show(n);$('d-'+n).onclick=()=>show(n)}
document.addEventListener('keydown',e=>{if(e.target.closest('button'))return;const i=SCREENS.indexOf(screen);if(e.key==='ArrowRight'&&i<2)show(SCREENS[i+1]);if(e.key==='ArrowLeft'&&i>0)show(SCREENS[i-1])});
function el(t,c,x){const e=document.createElement(t);if(c)e.className=c;if(x!=null)e.textContent=x;return e}
let toastTimer;function toast(m){const t=$('toast');t.textContent=m;t.classList.add('on');clearTimeout(toastTimer);toastTimer=setTimeout(()=>t.classList.remove('on'),3600)}
async function post(p,ok){const r=await fetch(p,{method:'POST',headers:{'X-Almond':'1'}});if(!r.ok){const t=await r.json().catch(()=>({detail:r.statusText}));toast(t.detail||'That didn’t work')}else if(ok)toast(ok);tick()}
$('quick').onclick=()=>post('/api/start?quick=true','Starting the quick pile');$('full').onclick=()=>post('/api/start?quick=false','Starting the full pile');
$('stop').onclick=()=>post('/api/stop','Stopped. Everything is frozen.');
const money=x=>'$'+Number(x||0).toLocaleString('en-US',{minimumFractionDigits:2,maximumFractionDigits:2});
const mmss=t=>Math.floor(t/60)+':'+String(t%60).padStart(2,'0');
const plural=(n,w)=>n+' '+w+(n===1?'':'s');
const STATE={opened:'reading',read:'read',done:'done',review:'needs you',awaiting_approval:'your yes',unreadable:'unreadable',quarantined:'unreadable'};
let shown=-1,runId=null,cardShown=false,trailCount=0;
function items(ul,list,emptyText){ul.replaceChildren(...(list.length?list:[null]).map(x=>{const li=el('li');if(!x){li.className='empty';li.style.background='transparent';li.style.padding='0';li.textContent=emptyText;return li}
 li.append(el('div','t',x.t));if(x.s)li.append(x.s instanceof Node?x.s:el('div','s',x.s));return li}))}
function cmd(id){const d=el('div','s');d.append('Say yes: ');d.append(el('code',null,'almond approve '+id));return d}
function phase(s){if(s.stop_raised||s.frozen)return 'stopped';if(s.starting&&s.status!=='running')return 'starting';return s.run_id?s.status:'idle'}
function renderNow(s,p){const c=s.counts||{},total=Math.max(s.total||0,(s.docs||[]).length),read=c.read||0;
 const pill=$('n-pill'),pulse=$('n-pulse');pill.className='pill';pulse.className='pulse';
 $('n-progress').hidden=p!=='running';$('n-options').hidden=p==='running'||p==='starting';$('n-info').hidden=!(p==='running'||p==='completed'||p==='halted');
 $('o-label').textContent=p==='completed'?'Run it again':'Start a run';
 let pt,h,sub;
 if(p==='idle'){pt='Ready';h='Clear the pile.';sub='Pick a pile and walk away. Almond reads every document, does what it safely can, and leaves you a short list.'}
 else if(p==='starting'){pt='Starting';pill.classList.add('hot');pulse.classList.add('live');h='Getting the pile ready.';sub='Resetting the sandbox and opening the documents.'}
 else if(p==='running'){pt='Working · '+mmss(s.elapsed_s||0);pill.classList.add('hot');pulse.classList.add('live');h=read<total?'Reading your pile.':'Taking care of it.';
  sub=`${read} of ${total} read. Now ${s.now}.`;$('n-bar').style.width=(total?Math.round(100*read/total):0)+'%'}
 else if(p==='stopped'){pt='Stopped';pill.classList.add('bad');h='Everything is frozen.';sub='The step in flight was cancelled, not finished. Nothing moves until a person runs almond resume.'}
 else{pt=(p==='completed'?'Done · ':'Stopped early · ')+mmss(s.elapsed_s||0);if(p!=='completed')pill.classList.add('bad');
  h=s.avoided!=null?`${money(s.avoided)} of ADHD tax, avoided.`:'All done.';
  sub=`${plural(total,'document')} cleared in ${mmss(s.elapsed_s||0)}. `+((s.pending||[]).length||(s.todo_list||[]).length?'Only what’s below is left for you.':'Nothing else needs you today.')}
 $('n-pilltext').textContent=pt;if($('n-hero').dataset.h!==h){$('n-hero').dataset.h=h;$('n-hero').textContent=h;if(h.includes('ADHD tax'))$('n-hero').append(tip('adhd_tax'))}$('n-sub').textContent=sub;
 const pend=s.pending||[],todo=s.todo_list||[];
 $('i-yes-n').textContent=p==='completed'?pend.length:(c.staged||0);$('i-yes-n').className='count'+((p==='completed'?pend.length:c.staged)?' hot':'');
 items($('i-yes'),p==='completed'?pend.map(a=>({t:a.what,s:cmd(a.id)})):[],p==='completed'?'Nothing waiting.':(c.staged?plural(c.staged,'thing')+' prepared so far.':'Nothing yet.'));
 $('i-todo-n').textContent=p==='completed'?todo.length:(c.todos||0);$('i-todo-n').className='count'+((p==='completed'?todo.length:c.todos)?' hot':'');
 items($('i-todo'),p==='completed'?todo.map(r=>({t:r.title,s:'First step: '+(r.first_step||'have a look')+' · about '+(r.minutes||5)+' min'})):[],p==='completed'?'Nothing to do.':(c.todos?plural(c.todos,'item')+' so far.':'Nothing yet.'));
 const did=[c.paid&&{t:`Paid ${plural(c.paid,'bill')}`,s:money(c.paid_total)+', each checked with the bank'},c.canceled&&{t:`Canceled ${plural(c.canceled,'subscription')}`,s:'Unused for months'},
  c.emails&&{t:`Sent ${plural(c.emails,'email')}`,s:'Only to saved contacts, from fixed templates'},c.reminders&&{t:`Set ${plural(c.reminders,'reminder')}`,s:'Before each deadline'}].filter(Boolean);
 $('i-done-n').textContent=c.done||0;items($('i-done'),did,'Nothing yet.');
 $('tint').style.opacity=p==='running'?Math.max(.35,total?read/total:0):(p==='completed'?1:.5)}
function renderLedger(s,p){const c=s.counts||{};
 $('l-pilltext').textContent={running:'Working',completed:'Finished',idle:'No run yet',starting:'Starting',stopped:'Stopped',halted:'Stopped early'}[p]||p;
 $('l-pulse').className='pulse'+(p==='running'||p==='starting'?' live':'');$('l-pill').className='pill'+(p==='running'||p==='starting'?' hot':p==='stopped'||p==='halted'?' bad':'');
 if(!s.run_id)return;$('l-hero').textContent=p==='running'?'Now '+s.now:p==='completed'?'Everything Almond did, and why':'Stopped: '+(s.now||'');
 $('l-run').textContent=`Run ${s.run_id} · ${mmss(s.elapsed_s||0)} · ${plural(c.model_calls||0,'model call')}`;
 const facts=[['Read',c.read],['Paid',c.paid?money(c.paid_total):0],['For your yes',c.staged],['Canceled',c.canceled],['Emails',c.emails],['Reminders',c.reminders],['To-dos',c.todos],['Blocked',c.blocked]];
 const fk=JSON.stringify(facts);if($('facts').dataset.k!==fk){$('facts').dataset.k=fk;$('facts').replaceChildren(...facts.map(([l,v])=>{const d=el('div','box fact'),lab=el('span','label',l+' ');if(l==='Blocked')lab.append(tip('blocked',true));d.append(lab,el('b',null,String(v??0)));return d}))}
 $('docs-n').textContent=s.docs.length;
 const dk=JSON.stringify(s.docs);if($('docs').dataset.k!==dk){$('docs').dataset.k=dk;$('docs').replaceChildren(...s.docs.map(d=>{const li=el('li','row');const lead=el('span','row-lead');lead.append(el('span','state '+d.state,STATE[d.state]||d.state));li.append(lead);
  const t=el('span','row-title',d.name);if(d.flags.length){t.append(el('br'));for(const f of d.flags.slice(0,3))t.append(el('span','tag',f.replaceAll('_',' ')));t.append(tip('flags'))}
  li.append(t,el('span','row-note',(d.kind||'').replaceAll('_',' ')));return li}))}
 const tr=$('trail'),bottom=tr.scrollTop+tr.clientHeight>=tr.scrollHeight-30;
 for(const f of s.feed){if(f.seq<=shown)continue;shown=f.seq;trailCount++;const li=el('li','row '+f.level);li.append(el('span','row-lead',f.ts),el('span','row-title',f.text));tr.append(li)}
 $('trail-n').textContent=trailCount;if(bottom)tr.scrollTop=tr.scrollHeight;
 if(s.card&&s.status!=='running'&&!cardShown){cardShown=true;const f=$('card');f.hidden=false;$('today-empty').hidden=true;
  const fit=()=>{try{f.style.height=(f.contentDocument.documentElement.scrollHeight+8)+'px'}catch(e){}};
  f.onload=()=>{fit();setTimeout(fit,300);$('today-wrap').classList.add('ready')};f.src='/today?embed=1&t='+Date.now()}}
let fails=0,loaded=false;
function finishLoading(){if(loaded)return;loaded=true;document.body.classList.remove('loading');$('trail').replaceChildren();
 if(!$('docs').dataset.k)$('docs').replaceChildren();if(!$('facts').dataset.k)$('facts').replaceChildren()}
async function tick(){let s;try{const r=await fetch('/api/state',{cache:'no-store'});if(!r.ok)throw new Error(r.status);s=await r.json();fails=0}
 catch(e){if(++fails>=4){const n=$('notice');n.className='notice bad';n.textContent='Can\u2019t reach the dashboard server. Is almond dashboard still running?'}return}
 finishLoading();
 if(s.run_id!==runId){runId=s.run_id;shown=-1;trailCount=0;$('trail').replaceChildren();cardShown=false;$('card').hidden=true;$('today-wrap').classList.remove('ready')}
 const p=phase(s),n=$('notice');
 if(p==='stopped'){n.className='notice bad';n.textContent='The kill switch is up. Every service is frozen and runs stop at once. A person clears it with almond resume.'}else n.className='notice';
 const now=new Date();$('clock').textContent=now.toLocaleTimeString([],{hour:'numeric',minute:'2-digit'})+' · '+now.toLocaleDateString([],{weekday:'long',month:'long',day:'numeric'});
 const busy=p==='running'||p==='starting'||p==='stopped';$('quick').disabled=busy;$('full').disabled=busy;
 renderNow(s,p);renderLedger(s,p);const hasCard=!!(s.card&&s.status!=='running');$('today-empty').hidden=hasCard;$('today-wrap').hidden=!hasCard;$('t-pill').className='pill'+(s.card&&p==='completed'?' hot':'')}
setInterval(tick,700);tick();
</script></body></html>""".replace("__ALMOND__", ALMOND_PATH).replace("__LOGO__", LOGO).replace("__GLOSSARY__", json.dumps(GLOSSARY))


def page() -> str:
    return PAGE

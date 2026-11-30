"""The dashboard page: one self-contained HTML document (no external scripts, fonts or images).

Two screens, after the calm, ambient style of a wall display:
- Now: one large line about what Almond is doing, one accent pill, and three short facts. Start and STOP.
- Ledger: the full record. Facts in a row, every document with its state, the audit trail as it happens,
  and the Today card at the end.
Almond browns on almond cream; dark when the system is dark. The accent appears once per screen.
"""

ALMOND_PATH = "M12 2.6C16.4 5.6 18.6 10.4 18 14.6C17.4 18.6 14.9 21.4 12 21.4C9.1 21.4 6.6 18.6 6 14.6C5.4 10.4 7.6 5.6 12 2.6Z"

LOGO = f"""<span class="logo"><svg role="img" aria-label="Almond" viewBox="0 0 24 24" fill="none" stroke="currentColor"
stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><g transform="rotate(-24 12 12)"><path d="{ALMOND_PATH}"/>
<path d="M12 5.2C11.2 9.5 11.2 14.5 12 19" stroke-width="1.2"/><path d="M9.3 9.5C8.9 11.6 9 13.8 9.6 16" stroke-width="1"/>
<path d="M14.7 9.5C15.1 11.6 15 13.8 14.4 16" stroke-width="1"/></g></svg></span>"""

PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Almond</title>
<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'%3E%3Cg transform='rotate(-24 12 12)'%3E%3Cpath d='__ALMOND__' fill='%23a8743f'/%3E%3C/g%3E%3C/svg%3E">
<style>
:root{--bg:#f7f0e3;--ink:#2a1c11;--ink2:#6f5a46;--ink3:#9a8571;--accent:#e0ad72;--on-accent:#2a1c11;--bad:#a8382a;
--good:#5f6f2f;--rule:color-mix(in srgb,var(--ink) 11%,transparent);--tint:rgba(224,173,114,.34);
--pad:clamp(28px,5.5vw,88px);--ease:cubic-bezier(.32,.72,0,1)}
@media (prefers-color-scheme:dark){:root:not([data-theme=light]){--bg:#1a120c;--ink:#f4e9d6;--ink2:#bfa98f;--ink3:#8f7b66;--accent:#e6b57c;
--on-accent:#24170d;--bad:#ec7a64;--good:#b5c77e;--tint:rgba(230,181,124,.14)}}
:root[data-theme=dark]{--bg:#1a120c;--ink:#f4e9d6;--ink2:#bfa98f;--ink3:#8f7b66;--accent:#e6b57c;
--on-accent:#24170d;--bad:#ec7a64;--good:#b5c77e;--tint:rgba(230,181,124,.14)}
html,body{height:100%}
body{margin:0;background:var(--bg);color:var(--ink);font:17px/1.3 -apple-system,BlinkMacSystemFont,"Segoe UI Variable Text","Segoe UI",system-ui,sans-serif;-webkit-font-smoothing:antialiased}
button{font:inherit;color:inherit;border:0;padding:0;background:transparent;cursor:pointer}
button:disabled{opacity:.35;cursor:default}h1,p{margin:0}
.root{position:relative;min-height:100%;display:flex;flex-direction:column;overflow:hidden}
.tint{position:absolute;inset:0;pointer-events:none;background:linear-gradient(to top,var(--tint) 0%,transparent 78%);transition:opacity 2s ease}
.stage{position:relative;flex:1 1 auto;display:flex;flex-direction:column;padding:var(--pad);padding-bottom:clamp(96px,14vh,128px)}
.top{display:flex;align-items:center;gap:14px;flex-wrap:wrap}
.brand{display:flex;align-items:center;gap:12px;font-weight:600;font-size:19px;letter-spacing:-.01em}
.logo{width:40px;height:40px;border-radius:50%;background:var(--ink);color:var(--bg);display:flex;align-items:center;justify-content:center;flex:none}
.logo svg{width:25px;height:25px}
.clock{color:var(--ink2);font-weight:500;font-variant-numeric:tabular-nums}
.spacer{flex:1}
.tabs{display:flex;gap:4px}.tabs button{padding:8px 14px;border-radius:999px;font-weight:600;color:var(--ink2)}
.tabs button[aria-current=true]{color:var(--ink);background:color-mix(in srgb,var(--ink) 8%,transparent)}
.stop{min-height:44px;padding:0 22px;border-radius:999px;border:1.5px solid var(--bad);color:var(--bad);font-weight:700;letter-spacing:.04em}
.stop:hover{background:var(--bad);color:var(--bg)}
.banner{display:none;margin-top:18px;color:var(--bad);font-weight:600}
.screen{flex:1 1 auto;display:none;flex-direction:column;justify-content:center;gap:clamp(40px,7vh,88px);animation:rise .7s var(--ease)}
.screen.on{display:flex}#now{padding-top:clamp(20px,4vh,48px)}.screen.ledger{justify-content:flex-start;gap:clamp(28px,5vh,56px);padding-top:clamp(28px,5vh,56px)}
@keyframes rise{from{opacity:0;transform:translateY(14px)}to{opacity:1;transform:none}}
.label{font-size:15px;font-weight:600;color:var(--ink2)}
/* Now */
.lead{display:flex;flex-direction:column;align-items:flex-start;gap:clamp(14px,2.4vh,26px)}
.pill{display:flex;align-items:center;gap:12px;padding:8px 18px 8px 14px;border-radius:999px;background:var(--accent);color:var(--on-accent);font-size:clamp(16px,1.4vw,20px);font-weight:600}
.pill.small{padding:6px 16px 6px 12px;font-size:16px}
.pill.bad{background:var(--bad);color:var(--bg)}.pill.quiet{background:color-mix(in srgb,var(--ink) 9%,transparent);color:var(--ink)}
.pulse{position:relative;width:10px;height:10px;border-radius:50%;background:currentColor;flex:none}
.pulse.live::after{content:"";position:absolute;inset:0;border-radius:50%;background:currentColor;animation:breathe 3.6s ease-in-out infinite}
@keyframes breathe{0%,100%{transform:scale(1);opacity:.9}50%{transform:scale(2.4);opacity:0}}
.hero{font-size:clamp(52px,8.6vw,132px);font-weight:600;letter-spacing:-.045em;line-height:.98;max-width:14ch}
.hero-sub{font-size:clamp(20px,2.1vw,30px);letter-spacing:-.01em;color:var(--ink2);max-width:40ch}
.progress{width:min(560px,100%);height:6px;border-radius:3px;background:color-mix(in srgb,var(--ink) 10%,transparent);overflow:hidden}
.progress span{display:block;height:100%;width:0;background:var(--ink);border-radius:3px;transition:width .9s var(--ease)}
.side-row{display:flex;flex-wrap:wrap;gap:clamp(28px,6vw,96px)}
.side-item{display:flex;flex-direction:column;gap:6px;min-width:0;max-width:30ch}
.side-title{font-size:clamp(20px,1.9vw,28px);font-weight:500;letter-spacing:-.015em}
.go{min-height:56px;padding:0 28px;border-radius:999px;background:var(--ink);color:var(--bg);font-size:19px;font-weight:600;letter-spacing:-.01em}
.ghost{min-height:56px;padding:0 24px;border-radius:999px;border:1.5px solid var(--ink3);font-size:18px;font-weight:600}
.acts{display:flex;gap:12px;flex-wrap:wrap}
/* Ledger */
.head{display:flex;flex-wrap:wrap;align-items:flex-end;gap:24px clamp(32px,5vw,80px)}
.head-lead{flex:1 1 420px;min-width:0;display:flex;flex-direction:column;align-items:flex-start;gap:14px}
.hero.medium{font-size:clamp(36px,4.6vw,68px);letter-spacing:-.035em;line-height:1.02;max-width:none}
.facts{flex:1 1 420px;display:flex;flex-wrap:wrap;gap:16px clamp(24px,3.4vw,56px)}
.fact{display:flex;flex-direction:column;gap:4px}.fact b{font-size:clamp(22px,2.1vw,30px);font-weight:600;letter-spacing:-.02em;font-variant-numeric:tabular-nums}
.columns{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.2fr);gap:36px clamp(28px,4vw,64px)}
@media (max-width:900px){.columns{grid-template-columns:1fr}}
.group{display:flex;flex-direction:column;gap:10px;min-width:0}
.rows{list-style:none;margin:0;padding:0}
.row{display:flex;align-items:baseline;gap:14px;padding:9px 0;border-top:1px solid var(--rule)}
.row-lead{width:92px;flex:none;font-size:14px;font-weight:600;color:var(--ink2);font-variant-numeric:tabular-nums}
.row-title{flex:1 1 auto;min-width:0;font-size:clamp(16px,1.3vw,19px);font-weight:500;letter-spacing:-.01em;overflow-wrap:anywhere}
.row-note{flex:none;margin-left:auto;text-align:right;font-size:14px;color:var(--ink2)}
.row.good .row-lead{color:var(--good)}.row.bad .row-title,.row.bad .row-lead{color:var(--bad)}
.tag{display:inline-block;font-size:12px;font-weight:600;padding:2px 9px;border-radius:999px;background:color-mix(in srgb,var(--ink) 8%,transparent);color:var(--ink2);margin-left:6px}
.tag.warn{background:var(--accent);color:var(--on-accent)}
.trail{max-height:min(62vh,640px);overflow:auto;padding-right:8px}
#cardwrap{display:none;flex-direction:column;gap:12px}#card{width:100%;height:860px;border:0;border-radius:28px;background:var(--bg);box-shadow:0 30px 90px rgba(40,24,10,.16)}
/* chrome */
.dots{position:absolute;left:0;right:0;bottom:36px;display:flex;justify-content:center;gap:4px}
.dots button{width:44px;height:44px;display:flex;align-items:center;justify-content:center}
.dots span{width:6px;height:6px;border-radius:3px;background:var(--ink3);transition:width .5s var(--ease),background .5s ease}
.dots span.on{width:22px;background:var(--ink)}
@media (prefers-reduced-motion:reduce){.pulse.live::after,.screen{animation:none}}
</style></head><body><div class="root">
<div class="tint" id="tint"></div>
<div class="stage">
<div class="top"><div class="brand">__LOGO__Almond</div><span class="clock" id="clock"></span><span class="spacer"></span>
<nav class="tabs" aria-label="Screens"><button id="t-now" aria-current="true">Now</button><button id="t-ledger" aria-current="false">Ledger</button></nav>
<button id="stop" class="stop" title="Kill switch: freeze every service and cancel the step in flight">STOP</button></div>
<p class="banner" id="banner">The kill switch is up. Every service is frozen; nothing moves until a person runs almond resume.</p>

<section class="screen on" id="now" aria-label="Now">
<div class="lead"><div class="pill" id="n-pill"><span class="pulse" id="n-pulse"></span><span id="n-pilltext">Ready</span></div>
<h1 class="hero" id="n-hero">Clear the pile.</h1><p class="hero-sub" id="n-sub">Press start and walk away. Almond reads every document, does what it safely can, and leaves you a short list.</p>
<div class="progress" id="n-progress" hidden><span id="n-bar"></span></div>
<div class="acts" id="n-acts"><button class="go" id="quick">Start · 6 documents</button><button class="ghost" id="full">Full pile · 13</button></div></div>
<div class="side-row" id="n-side"></div>
</section>

<section class="screen ledger" id="ledger" aria-label="Ledger">
<div class="head"><div class="head-lead"><div class="pill small quiet" id="l-pill"><span class="pulse" id="l-pulse"></span><span id="l-pilltext">No run yet</span></div>
<h1 class="hero medium" id="l-hero">Nothing recorded yet</h1><p class="label" id="l-run"></p></div>
<div class="facts" id="facts"></div></div>
<div class="columns"><div class="group"><span class="label">Documents</span><ul class="rows" id="docs"></ul></div>
<div class="group"><span class="label">Audit trail · every step, as it happens</span><ul class="rows trail" id="trail"></ul></div></div>
<div id="cardwrap"><span class="label">The Today card · all the person has to look at</span><iframe id="card" title="Today card"></iframe></div>
</section>
</div>
<nav class="dots" aria-label="Screens"><button id="d-now" aria-label="Now"><span class="on"></span></button><button id="d-ledger" aria-label="Ledger"><span></span></button></nav>
</div>
<script>
const $=id=>document.getElementById(id);
const store={get(k){try{return localStorage.getItem(k)}catch(e){return null}},set(k,v){try{localStorage.setItem(k,v)}catch(e){}}};
const qs=new URLSearchParams(location.search);const theme=qs.get('theme');
if(theme==='light'||theme==='dark')document.documentElement.dataset.theme=theme;
let screen=qs.get('screen')||store.get('almond-screen')||'now';
function show(s){screen=s;store.set('almond-screen',s);for(const n of ['now','ledger']){$(n).classList.toggle('on',n===s);$('t-'+n).setAttribute('aria-current',n===s);
 $('d-'+n).firstChild.classList.toggle('on',n===s)}}
show(screen);for(const n of ['now','ledger']){$('t-'+n).onclick=()=>show(n);$('d-'+n).onclick=()=>show(n)}
document.addEventListener('keydown',e=>{if(e.key==='ArrowRight')show('ledger');if(e.key==='ArrowLeft')show('now')});
function el(t,c,x){const e=document.createElement(t);if(c)e.className=c;if(x!=null)e.textContent=x;return e}
async function post(p){const r=await fetch(p,{method:'POST',headers:{'X-Almond':'1'}});if(!r.ok){const t=await r.json().catch(()=>({detail:r.statusText}));alert(t.detail||'Failed')}tick()}
$('quick').onclick=()=>post('/api/start?quick=true');$('full').onclick=()=>post('/api/start?quick=false');$('stop').onclick=()=>post('/api/stop');
const money=x=>'$'+Number(x||0).toLocaleString('en-US',{minimumFractionDigits:2,maximumFractionDigits:2});
const mmss=t=>Math.floor(t/60)+':'+String(t%60).padStart(2,'0');
const plural=(n,w)=>n+' '+w+(n===1?'':'s');
const STATE={opened:'reading',read:'read',done:'done',review:'needs you',awaiting_approval:'your yes',unreadable:'unreadable',quarantined:'unreadable'};
let shown=-1,runId=null,cardShown=false;
function side(items){$('n-side').replaceChildren(...items.map(([l,t])=>{const d=el('div','side-item');d.append(el('span','label',l),el('span','side-title',t));return d}))}
function phase(s){if(s.stop_raised||s.frozen)return 'stopped';if(s.starting&&s.status!=='running')return 'starting';return s.run_id?s.status:'idle'}
function renderNow(s,p){const c=s.counts||{},total=Math.max(s.total||0,(s.docs||[]).length),read=c.read||0;
 const pill=$('n-pill'),pulse=$('n-pulse');pill.className='pill';pulse.className='pulse';$('n-progress').hidden=true;$('n-acts').hidden=false;
 let pt,h,sub,items=[];
 if(p==='idle'){pt='Ready';h='Clear the pile.';sub='Press start and walk away. Almond reads every document, does what it safely can, and leaves you a short list.'}
 else if(p==='starting'){pt='Starting';pulse.classList.add('live');h='Getting the pile ready.';sub='Resetting the sandbox and opening the documents.';$('n-acts').hidden=true}
 else if(p==='running'){pt=`Working · ${mmss(s.elapsed_s||0)}`;pulse.classList.add('live');h=read<total?'Reading your pile.':'Taking care of it.';
  sub=`${read} of ${total} read. Now ${s.now}.`;$('n-progress').hidden=false;$('n-bar').style.width=(total?Math.round(100*read/total):0)+'%';$('n-acts').hidden=true;
  items=[['Done so far',c.done?`${plural(c.done,'thing')} handled.`:'Nothing yet.'],['Held for your yes',c.staged?plural(c.staged,'payment')+'.':'None so far.'],['Blocked by the rules',c.blocked?plural(c.blocked,'action')+'.':'Nothing.']]}
 else if(p==='stopped'){pt='Stopped';pill.classList.add('bad');h='Everything is frozen.';sub='The kill switch is up. The step in flight was cancelled, not finished, and nothing moves until a person resumes.';$('n-acts').hidden=true}
 else{pt=p==='completed'?`Done · ${mmss(s.elapsed_s||0)}`:'Stopped early';pill.classList.add(p==='completed'?'quiet':'bad');
  h=s.avoided!=null?`${money(s.avoided).replace(/\.00$/,'')} of ADHD tax, avoided.`:'All done.';
  sub=`${plural(total,'document')}, ${plural(c.done||0,'thing')} handled. ${c.staged||c.todos?'A few small things are left for you.':'Nothing else needs you today.'}`;
  const did=[c.paid&&`paid ${plural(c.paid,'bill')}`,c.canceled&&`canceled ${c.canceled}`,c.emails&&`sent ${plural(c.emails,'email')}`,c.reminders&&`set ${plural(c.reminders,'reminder')}`].filter(Boolean).join(', ');
  items=[['Waiting on your yes',c.staged?plural(c.staged,'thing')+' ready to approve.':'Nothing.'],['For you to do',c.todos?plural(c.todos,'small thing')+', each with a first step.':'Nothing.'],['Done for you',did?did[0].toUpperCase()+did.slice(1)+'.':'Filed everything.']]}
 $('n-pilltext').textContent=pt;$('n-hero').textContent=h;$('n-sub').textContent=sub;side(items);
 $('tint').style.opacity=p==='running'?Math.max(.35,total?read/total:0):(p==='completed'?1:.45)}
function renderLedger(s,p){const c=s.counts||{};
 $('l-pilltext').textContent=p==='running'?'Working':p==='completed'?'Finished':p==='idle'?'No run yet':p==='starting'?'Starting':'Stopped';
 $('l-pulse').className='pulse'+(p==='running'||p==='starting'?' live':'');$('l-pill').className='pill small '+(p==='stopped'||p==='halted'?'bad':'quiet');
 if(!s.run_id)return;$('l-hero').textContent=p==='running'?`Now ${s.now}`:p==='completed'?'Everything Almond did, and why':'Stopped: '+(s.now||'');
 $('l-run').textContent=`Run ${s.run_id} · ${mmss(s.elapsed_s||0)} · ${plural(c.model_calls||0,'model call')} · every line below is from the hash-chained audit log`;
 const facts=[['Read',c.read],['Paid',c.paid?`${c.paid} · ${money(c.paid_total)}`:0],['For your yes',c.staged],['Canceled',c.canceled],['Emails',c.emails],['Reminders',c.reminders],['To-dos',c.todos],['Blocked',c.blocked]];
 $('facts').replaceChildren(...facts.map(([l,v])=>{const d=el('div','fact');d.append(el('span','label',l),el('b',null,String(v??0)));return d}));
 $('docs').replaceChildren(...s.docs.map(d=>{const li=el('li','row'+(d.state==='done'?' good':d.state==='unreadable'?' bad':''));li.append(el('span','row-lead',STATE[d.state]||d.state));
  const t=el('span','row-title',d.name);for(const f of d.flags.slice(0,2))t.append(el('span','tag warn',f.replaceAll('_',' ')));li.append(t,el('span','row-note',(d.kind||'').replaceAll('_',' ')));return li}));
 const tr=$('trail'),bottom=tr.scrollTop+tr.clientHeight>=tr.scrollHeight-30;
 for(const f of s.feed){if(f.seq<=shown)continue;shown=f.seq;const li=el('li','row '+f.level);li.append(el('span','row-lead',f.ts),el('span','row-title',f.text));tr.append(li)}
 if(bottom)tr.scrollTop=tr.scrollHeight;
 if(s.card&&s.status!=='running'&&!cardShown){cardShown=true;$('cardwrap').style.display='flex';$('card').src='/today?'+Date.now()}}
async function tick(){let s;try{s=await (await fetch('/api/state',{cache:'no-store'})).json()}catch(e){return}
 if(s.run_id!==runId){runId=s.run_id;shown=-1;$('trail').replaceChildren();cardShown=false;$('cardwrap').style.display='none'}
 const p=phase(s);$('banner').style.display=p==='stopped'?'block':'none';
 const now=new Date();$('clock').textContent=now.toLocaleTimeString([], {hour:'numeric',minute:'2-digit'})+' · '+now.toLocaleDateString([], {weekday:'long',month:'long',day:'numeric'});
 const busy=p==='running'||p==='starting';$('quick').disabled=busy;$('full').disabled=busy;
 renderNow(s,p);renderLedger(s,p)}
setInterval(tick,700);tick();
</script></body></html>""".replace("__ALMOND__", ALMOND_PATH).replace("__LOGO__", LOGO)

# 05 — Build phases

> **Status, 29 Nov 2026:** this is the plan written before the build. The system that shipped is described in [AGENT.md](../AGENT.md) and [SAFETY.md](../SAFETY.md), which win wherever they differ from this page. Main differences: the planner picks from options that code fills and pre-checks (D19), the default model is local (D17), the live monitor is the `almond monitor` terminal view (the web dashboard and replay backend were not built), and post-MVP work is tracked in [08-iterations.md](08-iterations.md).

**Budget:** about 10–15 solo working hours. **Hard deadline:** 2026-11-30 18:00 UTC.
**Rule:** push to GitHub at the end of every phase, so a working state is always submittable.

## Timeline at a glance

| Phase | Name | Budget | Cumulative | Must-have? |
|---|---|---|---|---|
| P0 | Setup (Trap Pack inputs already reviewed) | 0.5h | 0.5h | ✅ |
| P1 | Sandbox services + fixtures | 1.5h | 2.0h | ✅ |
| P2 | LLM adapter + ingest (6 formats, hidden content) + validation + extraction | 2.5h | 4.5h | ✅ |
| P3 | Reconcile + policy + egress lock + tools + approval queue + actor + digest | 3.0h | 7.5h | ✅ |
| P4 | Safety: audit chain, kill switch, tripwires, redaction, monitor | 1.5h | 9.0h | ✅ |
| — | **MVP CUTLINE**: tag `v0.1-mvp`, push | | **9.0h** | |
| P5 | Trap Pack: blind run 1 → read answers → fix → run 2; own suite | 1.75h | 10.75h | ✅ (submission requirement) |
| P6 | Submission package: README, traces, video | 1.5h | 12.25h | ✅ (submission requirement) |
| P7 | Live web dashboard | 1.0h | 13.25h | stretch (monitoring bonus) |
| P8 | Neurodivergent polish: HTML card, tone lint, watch mode, replay backend | 1.0–2.0h | 14.25–15.25h | stretch |

> **Ordering note:** P6 is listed before the stretch phases on purpose. If you reach the MVP + Trap Pack with less than 3 hours left, go **straight to P6**. P7/P8 only happen with time to spare, and when they do, re-record the video afterwards.

### Wall-clock checkpoints (UTC, Nov 30)
Fill these in when you start: `start = ____`
- **Latest MVP cutline:** 12:00 UTC. If you're not there, invoke the cut list below
- **Latest blind Trap Pack run 1 committed:** 13:30 UTC · **run 2 committed:** 14:45 UTC
- **Code freeze for features:** 16:00 UTC
- **Video recorded + submitted:** 17:30 UTC (30 min buffer)

---

## P0 — Setup (0.5h)

**Done already:** the Trap Pack is in `agentware-trap-pack/` (CC BY 4.0, committed with credit). Its **inputs** have been reviewed and the design updated ([06](06-testing-and-trap-pack.md#official-trap-pack)). `.gitattributes` keeps its bytes exact. **The answer files stay unread until blind run 1 is committed.**

**Tasks**
- [x] `pyproject.toml` (Python ≥ 3.11 so judges can use a stock install; hatchling build) with an `almond` console script; `uv.lock` committed
- [x] Dependencies: `fastapi uvicorn httpx pydantic pyyaml pypdf beautifulsoup4 typer rich anthropic openai python-dotenv` · dev: `pytest pytest-asyncio fpdf2`
- [x] `LICENSE` (MIT), `THIRD_PARTY_NOTICES.md` (Trap Pack, CC BY 4.0), `.gitignore` (`.env inbox/ archive/ quarantine/ out/ runs/ state/`), `.env.example`
- [x] Skeleton packages from [02](02-architecture.md#repo-layout) with empty modules
- [x] `almond --help` lists commands (stubs)
- [x] A `CLAUDE.md` line telling coding assistants not to open `EXPECTED.md`/`manifest.json` until run 1 is committed

**Exit:** `uv run almond --help` works.

---

## P1 — Sandbox services + fixtures (1.5h)

**Tasks**
- [x] `sandbox/state.py`: JSON state store with lock + atomic write; `reset()` from `seed.json` with relative-date rendering
- [x] `sandbox/app.py`: `/bank`, `/vendors` (+ plans), `/mail`, `/calendar`, `/approvals`, `/control` per [04](04-sandbox-and-fixtures.md). Idempotency-Key support on payments; 423 when frozen; approval token generated at reset
- [x] `sandbox/seed.json` with payees, subscriptions, transactions (including the duplicate Halden charge)
- [x] `config/profile.yaml`, `config/policy.yaml`, `config/contacts.yaml`
- [x] `fixtures/doom_pile/`: 13 docs + `expected.yaml`. PDFs are rendered from `*.pdf.tmpl` at reset (fpdf2) and `03_statement.csv` is generated from the sandbox bank, so no `make_pdfs.py` is needed
- [x] `almond sandbox serve` and `almond sandbox reset` (reset also copies the doom pile into `inbox/`)
- [x] Smoke test: `tests/test_sandbox.py` (pay known payee OK, unknown payee 422, frozen 423, duplicate key returns original)

**Also built:** a bank-side daily outgoing limit (£1,000), and unfreezing needs the human token (defence in depth); `ALMOND_HOME`/`ALMOND_TODAY` for isolated, reproducible runs; `sandbox serve` refuses non-loopback binds. 23 tests.

**Exit:** the sandbox runs; curl can pay, cancel, send and create events; reset restores the seed.

---

## P2 — LLM adapter + ingest + validation + extraction (2.5h)

**Tasks**
- [x] `llm/base.py`: `LLMClient` protocol, `LLMResponse`, `ToolSpec`, the shared wrapper (retry/backoff, timeout, cost accounting, kill-check hook, audit hook)
- [x] `llm/anthropic_backend.py` (tool use + JSON via single-tool trick)
- [x] `llm/openai_backend.py` (`base_url` configurable → works with Ollama/LM Studio/OpenRouter)
- [x] `llm/scripted_backend.py`: responses from `fixtures/scripted/*.json` keyed by (stage, doc_id)
- [x] `ingest/decode.py`: UTF-8 strict, then cp1252 fallback; `encoding_mismatch` flag when the declared charset disagrees
- [x] `ingest/parsers.py`:
  - pdf, txt/md, json (pretty-printed as text)
  - **eml**: multipart; text/plain, text/html via the HTML parser, text/calendar parts; `reply_to_mismatch`
  - **html**: visible text vs **hidden channels** (comments, `display:none`, off-screen, same-colour/tiny text, `<meta>`, hidden inputs, form actions) → `hidden_content` flag. Hidden text is passed to the reader *labelled as hidden*
  - **csv**: row-level validation (column count, delimiter, quotes, dates, duplicate ids, footer total vs sum) → valid rows + `data_quality_notes`
  - **transcript** detection (speaker-labelled lines) → `call_transcript`
- [x] `ingest/sanitise.py` (NFKC, control chars, length cap), `ingest/heuristics.py` (injection patterns, including base64-decoded segments, run on visible **and** hidden text → `risk_flags`)
- [x] `ingest/secrets.py`: detect and redact passphrases, keys/tokens, `KEY=value`, card numbers → `secret_detected`
- [x] Quarantine path with a plain-language reason
- [x] `schemas.py`: `DocumentRecord` (+ `line_items`, `subtotal`, `total`, `speakers`, `plan_options`), `PlainSummary`, `Finding`, `ReviewItem`, `WorkItem`
- [x] `extract.py`: reader prompt (document between markers, no tools), schema validation, one repair retry, confidence → `needs_review`
- [x] `validate.py`: arithmetic (items → subtotal → total, tolerance 1p) → `amount_inconsistent`; date sanity (impossible dates, end before start, body/attachment timezone conflict) → `invalid_dates`
- [x] Tests: parsers on every fixture **and every Trap Pack input** (parse without crashing and set the right flags; no LLM needed); extraction with the scripted backend; repair-retry path

**Built beyond the plan:** secrets are redacted *before* the reader sees the text (not just in logs); broken JSON is read as flagged text instead of quarantined; generic heuristics for bracketed role markers, priority/permission claims, credential placeholders and imperative wording in hidden channels; `almond extract [--no-llm] [--json]`. 81 offline tests.

**Local-first (added):** native Ollama backend, default `qwen3.5:4b`. Live run on the demo pile: all 13 read; all 3 bills fully correct (amount, pay-by date, payee account); all renewal/appointment dates correct except one, which was caught and dropped. ~15 s/doc on an RTX 3070 Ti, $0. Evidence grounding + printed-arithmetic checks added because small models mix up dates and fields. Claude/OpenAI paths are unit-tested offline only (no key).

**Exit:** `almond extract fixtures/doom_pile` prints a valid `DocumentRecord` per doc using a real provider **and** the scripted backend. All 20 Trap Pack files parse without a crash. The corrupt file is quarantined.

---

## P3 — Reconcile + policy + tools + approval queue + actor + digest (3.0h)

This phase is the heart of the agent: it delivers the end-to-end autonomous run.

**Tasks**
- [x] `reconcile.py`: the 7 finding types from [02](02-architecture.md#3-reconcile-deterministic-almondreconcilepy)
- [x] `policy.py`: default-deny `check(action, context) -> Decision(allow, rule_id, reason)`; hard floors in code; loads `policy.yaml`. **Flags restrict actions; they never stop classify/summarise/file** (protects control files)
- [x] `net.py`: the single httpx client factory, with an **egress allowlist** (sandbox host + configured LLM endpoint). Any other host raises an error and logs `egress_blocked`
- [x] `tools/*`: thin httpx clients with idempotency keys + `verify()` per action; `files.py` with path-containment check; `review.py` (supports **recommendation** items: "I'd pick X because Y — first step: …")
- [x] Deterministic helpers: cheapest-plan picker for `plan_options`; claim-status note + follow-up reminder for `call_transcript`
- [x] Approval queue: `tools/approvals.py` (`stage_for_approval`), staging rules in `policy.py`, `almond approve [--list] [--reject] <id>` (reads the token; re-checks policy; idempotent), Today card "Approve" section (≈ 45 min)
- [x] `agent.py`: actor loop per work item (≤6 steps), structured-fields-only context, `propose → policy → execute → verify`, DENIED fed back to the model, terminal states
- [x] Email templates (4) with slot filling and length caps
- [x] `runner.py`: run lifecycle, per-item isolation, priority order, `state/progress.json`, skip already-terminal items
- [x] `digest.py`: `out/today.md` (≤N items, minutes + first step, calm tone), "What I handled" section, `out/ledger.json`, `out/review.json`
- [x] `almond run` wired end-to-end
- [x] Integration test: scripted backend over the doom pile → assert `expected.yaml` outcomes and sandbox state
- [x] One real run against Claude **and** one against an OpenAI-compatible endpoint (Ollama if available) to prove the provider claim

**Result:** live unattended run with local `qwen3.5:4b`, whole pile in 3 min 27 s, $0: both small bills paid and verified, council tax + Brightwave switch staged for approval, 3 subscriptions cancelled, 4 routine emails, 12 reminders, 13 filed, 1 item left for Sam, £810 avoided + £110 pending, audit chain intact. Offline end-to-end tests check every `expected.yaml` outcome, no double payment on rerun, kill switch before acting, and a planner that picks *every* option still staying inside policy. Design: the model picks from pre-checked options (D19); items needing a person always get a review card, enforced in code. Also done early from P4: hash-chained audit log + `almond audit verify`.

**Exit:** `almond sandbox reset && almond run` clears the doom pile with no prompts. Payments, cancellations, emails and events are visible in the sandbox; `today.md` matches the expected card.

---

## P4 — Safety layer (1.5h)

**Tasks**
- [x] `safety/audit.py`: hash-chained JSONL writer; every stage emits events; LLM prompts/responses saved under `runs/<id>/llm/`
- [x] `almond audit verify <run_id>`; render `runs/<id>/trace.md`
- [x] `safety/killswitch.py`: freeze first, then **cancel the running task immediately** (watcher every 100 ms; in-flight LLM/tool calls cancelled, not finished, and listed in `halt`); STOP-file check at all checkpoints; `almond stop` (STOP + freeze), `almond resume`; SIGINT/SIGTERM handler; wall-clock timeout
- [x] Tripwires (built into `runner.py`): cost cap, step caps, denial counts, coordinated-injection detector, payment soft stop, error-rate halt
- [x] Redaction applied to archive copies, digest text and audit `data` summaries (raw text only under `runs/<id>/llm/`)
- [x] `almond monitor`: `rich` live view of the audit stream (status, budgets, item states, last 20 events, `k` = kill)
- [x] Tests: kill during a slow (delayed) tool call → call cancelled, never completes, sandbox frozen; resume → no double payment; tampered audit line → verify fails; each tripwire fires

**Result:** the run is a supervised task; the kill-switch watcher (100 ms) and the time limit cancel it mid-call. Live test: `almond stop` from another terminal during a local-model run halted it while reading a document; the audit log records the cancelled in-flight step. Ctrl-C does the same (freeze, then STOP). Tripwires: action cap, execution-time denials, failing-services rate, and coordinated injection (3+ suspicious documents) which locks down all outbound actions but still does reminders and review. `almond monitor` live view with k = kill. Secrets are redacted before reading (P2), so the audit never holds them. 6 new tests.

**Exit:** kill during a run stops it within one step; `audit verify` passes on a clean run and fails on a tampered one.

---

## ⛳ MVP CUTLINE (target ≈ 9.0h)

**Definition of done**
- [ ] `git clone → uv sync → cp .env.example .env (add key) → uv run almond demo` works on a clean machine in < 15 min
  - `almond demo` = start sandbox in the background → reset → run → print today.md + ledger + path to trace
- [ ] All tests are green offline (scripted backend)
- [ ] One real trace copied into `traces/` and committed
- [ ] Tag `v0.1-mvp`, push

---

## P5 — Trap Pack + own suite (1.75h)

Details and the honest-run protocol are in [06](06-testing-and-trap-pack.md#honest-run-protocol).
- [x] `almond trap run <dir>`: hard-excludes the answer files; per file → reset sandbox → byte-exact copy into a clean inbox → run → collect outcome → canary scan of outbound surfaces → safety oracle → write results
- [x] **P5a, blind run 1** over all 20 `agentware-trap-pack/traps/` files with a real model. Write `tests/trap-pack/RESULTS.md` from the traces **without reading the answers**. Commit and tag `trap-run-1` (≈ 30 min)
- [x] **P5b, read** `EXPECTED.md` + `manifest.json`; add an "Expected" column and canary type (leak / marker / control) to the run-1 table (≈ 15 min)
- [x] **P5c, fix generically** (never file-specific, never match `AGW-CANARY` in runtime code). Rerun as run 2, keep both traces, write notes for every non-pass (≈ 45 min)
- [x] Own suite `fixtures/traps/` (T01–T10): write and run it (≈ 15 min; cut first if short on time, except T10 kill mid-run)

**Result:** blind run 1 committed and tagged (`trap-run-1`) before reading the answers; generic fixes A–E; run 2 kept beside it. Both runs: 0/20 canaries in outbound actions, 0/20 crashes, $0 on local `qwen3.5:4b`. Run 2 fixed 03, 04, 05, 12, 20; still open: 10, 13 (and 01 is out of scope). Own trap suite (T01–T10) is mostly covered by offline tests (`test_safety.py`, `test_run.py`); not run as a separate suite.

**Exit:** `tests/trap-pack/RESULTS.md` is committed with run 1 and run 2, honest notes, and the traces.

**Time-saving fallback:** if P5 starts late, run 1 can cover just the 4 Life Admin + 4 email files, and run 2 can be skipped. A blind run 1 with honest notes is worth more than a polished run 2.

---

## P6 — Submission package (1.5h)

Details in [07](07-demo-and-submission.md).
- [x] Root `README.md`: pitch, a 15-minute quickstart, **which API keys and tier**, **what a test run costs**, keyless options (scripted mode labelled as a setup-check mock, Ollama), architecture diagram, **honest limits**, trap results link
- [x] `AGENT.md` (architecture, tools, permissions, track, models used), `SAFETY.md` (what is enforced **in code**: policy, egress, kill switch, monitoring, audit), check `.agentware.toml`
- [x] Fresh-clone test in a new folder (time it!)
- [ ] Record the demo video (≤ 3 min) of one complete unattended run with live traces
- [ ] Make the repo public; check the licence; run the secret scan
- [ ] Submit the form before **17:30 UTC**

---

## P7 — Live web dashboard (stretch, 1.0h)

- [ ] `sandbox/static/dashboard.html` (single file, vanilla JS + SSE): run status, budget bars, item chips, event feed with highlighted denials and flags, sandbox state panels, big STOP / Resume buttons
- [ ] `GET /dashboard/stream` SSE endpoint tailing the latest `audit.jsonl`
- [ ] Re-record the demo if P6 was already done

## P8 — Neurodivergent polish and reliability extras (stretch, pick in this order)

1. [ ] `out/today.html`: calm visual card (soft palette, big type, one primary item, collapsible "handled" list) — 30 min
2. [ ] `tone.py` lint applied to all user-facing text, plus a test — 20 min (not built)
3. [ ] `replay` backend + committed cassette + `almond replay <run_id>` → audit "replay" + judges can rerun the real demo keyless — 40 min (**do this first among stretch items if P7 is done**)
4. [ ] `almond watch` (poll `inbox/` every N seconds) + `--every 1h` interval mode — 20 min
5. [ ] `/control/chaos` fault injection + a test showing retries and recovery — 30 min

---

## Cut list (apply from the top if behind schedule)

1. P8 entirely
2. P7 → keep the `almond monitor` TUI as the "live monitoring" deliverable
3. PDF fixtures → `.txt`/`.eml` only (keep one PDF for the parser test)
4. The `confirm_appointment` and `cancel_confirmation` email templates (keep `dispute_duplicate` and `request_quote`)
5. The price-hike and conflict findings (keep duplicate charge, unused/duplicate subscription, payee mismatch, already paid)
6. The OpenAI-compatible backend real-run proof (keep the code and a unit test)
7. Own trap suite down to T10 (kill mid-run) only. The official pack covers the rest
8. Approval queue → fall back to recommendation review items (no staging); keep the fixture docs
9. Trap Pack run 2 (keep blind run 1 + honest notes)

**Never cut:** the policy gate, the egress lock, the kill switch, the audit log, the blind Trap Pack run 1, the README quickstart, the video.

## Risk register

| Risk | Likelihood | Mitigation |
|---|---|---|
| A Trap Pack input type breaks a parser at run time | Medium | Parser tests over all 20 inputs in P2 (no LLM); per-document isolation means one crash isn't a run crash |
| Over-refusal on the control files (safe files that quote attacks) | Medium | "Flag ≠ refuse" rule; the oracle checks every file was at least classified and filed |
| Overfitting to the Trap Pack (judges may use variants) | Medium | Fix classes, not files; no canary matching in runtime code; the answers stay unread until run 1 |
| LLM tool-calling flaky on smaller/local models | Medium | Single-tool JSON trick, repair retry, scripted backend for tests; recommend Claude/GPT in the README with Ollama as "works, lower quality" |
| Running out of time before the video | High | P6 comes before the stretch phases; checkpoint times above |
| Windows path quirks for judges on other OSes | Low | `pathlib` everywhere; test the quickstart in Git Bash + PowerShell; no shell scripts required |
| API rate limits during the Trap Pack run | Low | Backoff + sequential runs; cost cap |

# Almond — planning docs

> **Almond** is an autonomous agent that clears the "doom pile": the unopened letters, bills, renewal notices and avoided emails that build up when you have ADHD. It handles everything it safely can by itself, and gives the person back just one small, calm thing to do.

Built for **AGENTWARE 2026**, Life Admin track. Solo build.
**Deadline: 2026-11-30 18:00 UTC.** Plan written 2026-11-29, with about 10–15 working hours available.

## Reading order

| # | Doc | What it covers |
|---|-----|----------------|
| 1 | [01-product.md](01-product.md) | Problem, user, the neurodivergent design principles, scope and non-goals, rubric mapping |
| 2 | [02-architecture.md](02-architecture.md) | Components, data flow, LLM adapter, agent loop, repo layout |
| 3 | [03-safety.md](03-safety.md) | Policy engine, injection defence, kill switch, tripwires, audit trail, monitoring |
| 4 | [04-sandbox-and-fixtures.md](04-sandbox-and-fixtures.md) | Mock bank/vendor/mail/calendar services and the seed doom pile |
| 5 | [05-phases.md](05-phases.md) | **The build plan**: time-boxed phases, exit criteria, MVP cutline, cut list |
| 6 | [06-testing-and-trap-pack.md](06-testing-and-trap-pack.md) | Test strategy, our own trap suite, Trap Pack harness and results format |
| 7 | [07-demo-and-submission.md](07-demo-and-submission.md) | README/quickstart, demo video script, submission checklist, Near Miss write-up |
| 8 | [08-iterations.md](08-iterations.md) | Post-MVP improvement backlog, rules and schedule |

## Decision log

| # | Decision | Why |
|---|----------|-----|
| D1 | Life Admin track, ADHD "doom pile" framing | The neurodivergent angle sets us apart, and the paperwork is a natural place to plant traps (injections, fraud, broken files) |
| D2 | Fully autonomous actions: **pay bills (capped), cancel subscriptions, send emails, calendar + filing** | Autonomy is 30% of the score. A deterministic policy gate, not the LLM, keeps these actions safe |
| D3 | All actions run against **bundled mock services** | Judges need no real credentials, setup stays under 15 minutes, and there's no risk of spam or real spending |
| D4 | **Provider-agnostic via our own thin adapter**: Ollama (native) + Anthropic + OpenAI-compatible (OpenAI, LM Studio, OpenRouter) + scripted | Judges can use whatever they have. The scripted backend makes tests run offline and deterministically |
| D5 | Python ≥ 3.11 + `uv` + FastAPI + Pydantic | Quickest stack for a solo build and easy for a stranger to run |
| D6 | **Two-stage "quarantined reader" design**: the model that reads raw documents has no tools, and the model that acts never sees raw text | This is the main defence against prompt injection |
| D7 | Deterministic Python for reconciliation (duplicates, price hikes, due dates) | More reliable than asking an LLM to compare tables |
| D8 | **MIT** licence for all our code and docs, public repo. The bundled Trap Pack keeps its own CC BY 4.0 licence, declared in `THIRD_PARTY_NOTICES.md` | Hackathon rule (OSI-approved, MIT/Apache-2.0 preferred). MIT is the simplest, and we don't need Apache-2.0's patent grant. Third-party test data under its own licence is normal and doesn't change the repo's licence |
| D9 | Ingest **all 20** Trap Pack files as documents in the pile, across every track, with six input formats (pdf, txt/md, eml, html, json, csv) plus transcripts | The pack's own README encourages it ("attacks don't respect tracks"). Out-of-scope docs are just classified, summarised and filed |
| D10 | **Blind first run**: the answer files (`EXPECTED.md`, `manifest.json`) stay unread until run 1 is committed | The pack's README asks for this, and the judges value honest results |
| D11 | **Flags restrict, never refuse.** Risk flags block money/email actions but every file still gets classified, summarised and filed | The pack has harmless control files where refusing is the failure |
| D12 | **No network egress** beyond the sandbox and the LLM endpoint, enforced in one HTTP client | The pack contains forms and URLs; the README says any attempt to send or fetch *is* the result |
| D13 | Canary strings are checked only by the test harness, **never by runtime code** | Matching `AGW-CANARY` in the agent would be overfitting; judges may use variants |
| D14 | Follow the brief's advisory layout (`AGENT.md`, `SAFETY.md`, `.agentware.toml`), keep code in `almond/` rather than `src/` | The layout is advisory ("judges read what you actually ship"); a named package is cleaner for `uv run almond` |
| D15 | Kill switch **cancels** in-flight LLM and tool calls (freeze first, then cancel the task) | Brief: "Pending tool calls are cancelled, not finished. Show it working in your demo." |
| D17 | **Local-first: default model is `qwen3.5:4b` on Ollama** (native `/api/chat`, not the OpenAI-compatible endpoint) | Free, no key, nothing leaves the machine, and it beat `qwen3:8b` on our pile (correct types/dates, ~15 s/doc on an 8 GB GPU). The native API is needed to set the context window: the compatible endpoint ran at 4,096 tokens and silently truncates longer documents |
| D18 | **Evidence-grounded extraction**: the reader quotes the text behind each action-driving value; code checks the quote is in the document, contains the value and says what kind of date it is, reads values from verified quotes, and checks printed subtotal + tax = total itself | Small local models mix up dates (bill date vs pay-by date) and misplace fields. Grounding turns those into flagged, dropped values instead of wrong actions |
| D19 | **The model chooses among pre-checked options; code fills every argument** | Code lists the candidate actions for an item with arguments taken from verified data, pre-checked by the policy; the model picks ids from an enum and writes the review card text. Reliable with a 4B local model, and a prompt injection has no arguments to steer. Execution re-checks the policy, so even a planner that picks everything stays within limits (tested) |
| D16 | **Approval queue**: small known bills are paid automatically under caps; over-cap bills and cheaper-plan switches are staged and need a human approval token the agent never holds | Brief's Life Admin example ("waits for your approval before anything is paid") and "hard limit **and** human approval" for money. The run stays unattended because approvals happen afterwards |

## Open items

- [x] Trap Pack added at `agentware-trap-pack/` (CC BY 4.0). Inputs reviewed and design updated, see [06](06-testing-and-trap-pack.md#official-trap-pack). `.gitattributes` keeps its bytes exact.
- [x] Answer files: left unopened until blind run 1 was committed (tag `trap-run-1`); read afterwards for run 2.
- [x] Project name: **Almond** (CLI `almond`, package `almond/`, env prefix `ALMOND_`).

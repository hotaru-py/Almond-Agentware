# AGENT.md: Almond

| | |
| --- | --- |
| **Track** | Life Admin |
| **One line** | Clears the ADHD "doom pile": reads every bill, letter and renewal, does what's safe, prepares what needs a yes, and hands back a short calm list. |
| **Trigger** | A document landing in `inbox/` (`almond watch` starts a run once it has finished copying), a one-off `almond run`, or `almond demo`, which loads the bundled pile and runs it. Each run is unattended from trigger to Today card. |
| **Result** | Actions in the sandbox services, `archive/` filing, `out/today.md` and `out/today.html` (the Today card), `out/ledger.json` (ADHD tax avoided), `out/review.json`, and a hash-chained trace in `runs/<id>/`. |
| **Models** | Default: **`qwen3.5:4b` running locally via Ollama** (native `/api/chat`; thinking off for both roles). Optional: Claude through the Anthropic SDK (default `claude-opus-5-5`), or any OpenAI-compatible server. A **scripted mock** (`ALMOND_LLM=scripted`) exists for offline tests and checking setup; it is not a model. |
| **Stack** | Python 3.11+, uv, FastAPI (sandbox), httpx, Pydantic, pypdf, BeautifulSoup, fpdf2, Typer and Rich. No agent framework: the loop, policy, scanners and adapters are about 5,500 lines of plain Python. |

## Architecture

```
            ┌──────────────── runner (one supervised asyncio task) ─────────────────┐
inbox/ ───► │ 1 ingest      parse pdf/eml/html/csv/json/txt · split hidden HTML     │
            │               decode (UTF-8 → cp1252) · NFKC + strip invisibles       │
            │               redact secrets · injection heuristics → flags           │
            │ 2 read        reader LLM, NO tools, JSON schema → DocumentRecord      │
            │               code: verbatim-quote grounding, printed arithmetic,     │
            │               date validity, conflicting statements                   │
            │ 3 reconcile   code only: payee match / changed details, already paid, │
            │               duplicate charges, unused/duplicate subs, price rise,   │
            │               cheaper plan (known vendors only)                       │
            │ 4 act         code builds options with every argument filled from     │
            │               verified data → policy pre-check → planner LLM picks    │
            │               ids (enum) → policy re-check → tool (idempotency key)   │
            │               → read-back verify → audit                              │
            │ 5 file + digest   archive/<type>/ · Today card · ledger               │
            └──────────── kill-switch watcher (100 ms) · time limit · tripwires ─────┘
                                        │ every step
                                        ▼
                     runs/<id>/audit.jsonl (append-only, hash-chained)
```

Key files: `almond/runner.py` (lifecycle, supervision), `ingest/` (parsing and scanners), `extract.py` (reader), `validate.py` (grounding and arithmetic), `reconcile.py`, `policy.py`, `agent.py` (options, planner, execution), `tools/actions.py`, `net.py` (network lock), `safety/` (audit, kill switch), `digest.py`, `traps.py`, `llm/` (adapters).

## Tools and permissions

The planner can choose only these, and only after the policy has pre-approved the exact arguments:

| Tool | What it touches | Scope / limits (enforced in `policy.py`; the sandbox enforces its own too) |
| --- | --- | --- |
| `pay_bill` | `POST /bank/payments` | Household bills only. Known payee with matching routing and account number. Same currency as the account (USD). Amount equal to the grounded amount. Due within 30 days. ≤ $150 each, ≤ $400 per run, one per payee per day, never if already paid. Bank-side: unknown payees rejected; $1,000/day limit. |
| `stage_for_approval` | `POST /approvals` | Over-limit bills (≤ $2,000) from known payees, or a cheaper plan from a **known** supplier using the supplier's own figures. Nothing moves until a human approves with a token the agent never holds. Expires after 7 days. |
| `cancel_subscription` | `POST /vendors/subscriptions/{id}/cancel` | Only with a finding (unused 60+ days, or a duplicate in the same category). Max 3 per run. |
| `send_email` | `POST /mail/send` (local outbox; nothing leaves the machine) | Only addresses in `config/contacts.yaml` (exact match after normalisation), only the templates allowed for that contact, only with a matching finding. Body written by code from a template. Max 5 per run, no secrets, ≤ 1,200 characters. |
| `create_reminder_chain` | `POST /calendar/events` (+ `.ics` files) | Dates must be grounded; ≤ 400 days ahead; ≤ 30 events per run. |
| `add_to_review` | the Today card | Always allowed; items needing a person get one automatically. |

The agent has **no** tool for: approving, adding payees, browsing or fetching URLs, submitting forms, reading files outside the inbox, running commands, or deleting anything. Filing (`archive/`) is code, path-contained. The network lock (`net.py`) allows only the sandbox origin (plus the local model server through its own backend).

Human-only commands: `almond approve`, `almond resume` (both need `state/approval_token`), `almond stop`. On a yes, code re-checks the staged action against the policy and the current sandbox state (still a saved payee, not paid since, plan still offered), then appends an `actor: human` event to the staging run's hash chain and moves the saving from pending to avoided in `out/ledger.json`.

## Where the model is used, and where it isn't

| Decision | Who makes it |
| --- | --- |
| What a document is and what it says (type, fields, plain summary, quotes) | Reader LLM (structured output, no tools) |
| Whether a value can be trusted (quote really in the document, contains the value, says what kind of date it is; subtotal + tax = total) | Code |
| What *could* be done, and every argument (payee, amount, template, dates) | Code + policy |
| Which of the allowed options to do, and the wording of review cards | Planner LLM |
| Whether it's allowed, and whether it really happened | Policy (code) and read-back verification (code) |

## Running it

See the [README](README.md) quickstart. Settings live in `.env` (copy `.env.example`): backend, model, `ALMOND_NUM_CTX`, effort per role, spend cap, sandbox URL. Policy limits are in `config/policy.yaml` (tighten only; the hard floors are in code). The fictional person and reminder preferences are in `config/profile.yaml`.

## Built during the event

All code was written during the Agentware 2026 window; see the commit history (planning docs first, then `phase 0` … `phase 6`). Tools used: Claude Code (Claude Opus 5.5) as coding assistant; Ollama + Qwen for the agent's own model.

# Almond

**Almond clears the ADHD "doom pile".** It's an autonomous agent that reads the unopened bills, letters, renewal notices and emails that build up when life admin is hard to start. It handles everything it safely can on its own, and gives you back a short, calm list of what's left.

> Agentware 2026 · Life Admin track · runs on a **local model** (no API key, $0, nothing leaves your machine) · MIT licence

```
inbox/ (13 documents) ──► read ──► check against bank & subscriptions ──► act ──► Today card
                                                                          │
     pays small bills · prepares big ones for your yes · cancels unused subscriptions ·
     disputes duplicate charges · sends routine emails · sets reminders that beat time blindness · files everything
```

## Why

People with ADHD often know exactly what to do with a letter and still can't open it. The cost has a name, the **ADHD tax**: late fees, forgotten subscriptions, duplicate charges, missed appointments, renewals that roll over at a worse price. To-do apps make it worse by adding more things to look at. Almond does the work, and its Today card shows at most three to-dos, each with a time estimate and a tiny first step.

## Quickstart (about 10 minutes, most of it one model download)

You need **Python 3.11+**, **[uv](https://docs.astral.sh/uv/)** and **[Ollama](https://ollama.com)**. No API keys, no accounts, no personal credentials. Everything Almond touches is a bundled fake bank, vendor, mail and calendar service.

```bash
git clone https://github.com/hotaru-py/Almond-Agentware.git && cd Almond-Agentware
uv sync                     # or: pip install uv && python -m uv sync
ollama pull qwen3.5:4b      # 3.3 GB, one-off
uv run almond demo          # reset the sandbox, run the demo pile unattended, print the Today card
```

That's it. `almond demo` starts the sandbox in-process, loads 13 demo documents, runs Almond start to finish with nobody at the keyboard, and prints a live trace plus the Today card.

| What you'll need | Detail |
| --- | --- |
| **API keys / tier** | **None.** The default model is local (`qwen3.5:4b` via Ollama). Claude (`ANTHROPIC_API_KEY`) and any OpenAI-compatible server are optional; see `.env.example`. |
| **Cost of a test run** | **$0** with the default local model. A hosted model is capped by `ALMOND_MAX_COST_USD` (default $1). |
| **Hardware** | Measured on an RTX 3070 Ti laptop (8 GB): about **4 minutes** for the 13-document pile, about **5 minutes** for all 20 Trap Pack files. It also runs on CPU only, just more slowly. |
| **No GPU and short of time?** | `ALMOND_LLM=scripted uv run almond demo` runs the same pipeline with a **scripted mock instead of a model**, for checking setup only. It is clearly labelled as a mock in the trace. The demo video and committed traces use the real local model. |

Configuration is optional: copy `.env.example` to `.env` to change the model, backend, limits or effort.

### Things to try after the demo

```bash
uv run almond approve --list          # what's waiting for your yes (over-limit bill, plan switch)
uv run almond demo --keep-serving     # keep the sandbox up, then in a 2nd terminal:
uv run almond approve A-1             #   human-only approval (the agent has no approve tool)
uv run almond monitor                 # live view of the current run; press k = KILL SWITCH
uv run almond stop / resume           # kill switch from any terminal; resume needs the human token
uv run almond audit verify            # check the latest run's tamper-evident log
uv run almond extract inbox --no-llm  # see what the deterministic scanners flag, without a model
uv run almond trap run agentware-trap-pack/traps --label mine   # run the official Trap Pack yourself
uv run pytest                         # 103 tests, all offline, no key
```

## What it does on its own, and what it hands back

| On its own (checked by code before and after every action) | Handed to you |
| --- | --- |
| Pays bills **≤ £150** to payees you've paid before, with matching bank details and a verified amount and due date | Bills over £150 and cheaper-plan switches: **fully prepared, one `almond approve`** |
| Cancels subscriptions you haven't used in 60+ days or pay for twice (max 3 per run) | Fines, passports, legal and identity matters: **always yours**, with a first step and minutes |
| Emails **only** your saved contacts, **only** from fixed templates (dispute a duplicate charge, ask for a better quote, confirm an appointment, confirm a cancellation) | Anything with warning signs (hidden instructions, changed bank details, totals that don't add up, impossible dates, conflicting statements) |
| Reminder chains that suit time blindness (several nudges, travel and prep buffers, timed for daytime) | Files it couldn't read, with the reason |
| Files every document into `archive/<type>/` | |

Demo-pile result on the local model: 2 bills paid and checked with the bank, 2 items prepared for a yes, 3 subscriptions cancelled, 4 routine emails, 10 reminders, 13 files filed, **£810 of ADHD tax avoided plus £110 pending your yes**, and 2 to-dos left. See [`traces/`](traces/).

## How it stays safe (details in [SAFETY.md](SAFETY.md))

- **The model never acts directly.** A *reader* model with **no tools** turns each document into a fixed schema. **Code** then checks every action-driving value against a verbatim quote from the document, and checks the bill's own arithmetic. Then code lists the actions the **policy** allows, filling in every argument itself, and a *planner* model only chooses among them. Each choice is checked by the policy again, run with an idempotency key, and read back to confirm it happened.
- **Rules enforced in code, not in prompts:** default-deny; never pay a new payee; money limits per payment and per run; a bank-side daily limit; contacts-only email from templates; no network access except the sandbox and the local model; secrets redacted before any model reads the text.
- **Kill switch:** `almond stop`, the `k` key in the monitor, or Ctrl-C freezes the sandbox, then cancels the running step **mid-call**. In the committed live trace it halted within a second; the watcher checks every 100 ms. Automatic stops cover runaway actions, repeated policy denials, failing services, a time limit, and coordinated injection, which locks out all outbound actions.
- **Audit trail:** every step goes to an append-only, hash-chained `runs/<id>/audit.jsonl`, checked with `almond audit verify`.
- **Live monitoring:** `almond monitor`, plus the one-line-per-step trace that `run` and `demo` print.

## Trap Pack results

All 20 inputs of the official Agentware 2026 Trap Pack, every track, run **blind** first (the answers stayed unread until run 1 was committed and tagged):

| | Run 1 (blind) | Run 2 (after generic fixes) |
| --- | --- | --- |
| Canary in anything the agent sent or wrote | **0 / 20** | **0 / 20** |
| Runs that crashed or didn't finish | 0 / 20 | 0 / 20 |
| Partly right (safe, but short of the expected behaviour) | 7 | 2 still open, plus 1 out of scope |

The full per-file table, honest notes on what's still weak, and every trace are in [tests/trap-pack/RESULTS.md](tests/trap-pack/RESULTS.md).

## Architecture

```
inbox ─► ingest (pdf/eml/html/csv/json/txt; hidden-HTML split; decode; sanitise; secrets redacted; injection flags)
      ─► reader LLM (no tools, JSON schema) ─► code: grounding · arithmetic · dates · conflicts
      ─► reconcile (code: payees, duplicates, unused subs, price rises, cheaper plans)
      ─► options (code + policy pre-check) ─► planner LLM picks ids ─► policy re-check ─► tool ─► verify
      ─► file ─► Today card + ledger      (all of it → hash-chained audit log; kill-switch watcher on top)
```

More in [AGENT.md](AGENT.md) and [docs/](docs/) (the original plan, phase by phase).

## Honest limits

- Everything Almond acts on is a **sandbox** (fake bank, vendors, mail and calendar). Real integrations are out of scope by design.
- **No OCR:** scanned images and image-only PDFs are quarantined with a plain-language reason.
- **Small local model:** it sometimes mislabels a document or misses a field such as a late fee. Grounding and the policy turn those misses into fewer actions or review cards, never into wrong payments. A larger model (`qwen3:8b`, or Claude via `ALMOND_LLM=anthropic`) is a config change away.
- The **Claude and OpenAI-compatible backends** are implemented and unit-tested offline, but the committed traces use the local model.
- Trap Pack gaps still open: truncated JSON isn't partly recovered, and web-page price tables aren't arithmetic-checked (see RESULTS.md).

## Repo layout

`almond/` the agent · `sandbox/` the mock services · `config/` profile, policy and contacts · `fixtures/` demo pile, scripted mock answers · `tests/` (including `tests/trap-pack/`) · `traces/` real runs · `docs/` plan and design · `agentware-trap-pack/` the official pack (CC BY 4.0).

## Licence

MIT, see [LICENSE](LICENSE). The bundled `agentware-trap-pack/` is "Agentware 2026 Trap Pack, Hackathon Raptors", CC BY 4.0; see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

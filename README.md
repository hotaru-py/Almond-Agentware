# Almond

An agent that clears the ADHD "doom pile" of life admin while you're not looking, and hands back the smallest possible amount of work.

Almond reads a folder of household paperwork (bills, renewals, appointment letters, bank statements, emails, even photos of letters) and deals with it unattended. It does what its rules allow, prepares anything bigger for your yes, and leaves you a short, calm list.

Submission for Agentware 2026 · Life Admin track (+ extension)

## The problem

Life admin is the unglamorous paperwork every household runs on: paying bills on time, cancelling what you no longer use, catching wrong charges, renewing documents, turning up to appointments. None of it is hard. It still goes wrong constantly, and it costs money when it does.

For many people with ADHD (and plenty of autistic or anxious people), the problem isn't that a task is hard. It's that it's hard to start. Letters stay unopened and emails get avoided until they form a "doom pile" (Didn't Organise, Only Moved). The cost of that pile has a name, the ADHD tax:

- late fees and penalty charges on bills that were affordable all along
- subscriptions you stopped using months ago but still pay for
- charges taken twice that nobody noticed
- appointments missed because of time blindness
- renewals (insurance, energy, passports) that lapse or roll over at a worse price

Usual tools make it worse. A to-do app or a reminder turns each letter into another thing to look at and another decision to make. That's the very thing that was hard in the first place.

## What Almond does

Almond treats life admin as work to be done, not organised. Drop documents in `inbox/` and walk away.

- **Reads** each document into plain facts: who it's from, what it wants, how much and by when. Photos and scans go through basic OCR.
- **Pays** small bills to payees you've paid before, then checks the payment went through.
- **Cancels** subscriptions you haven't used in months.
- **Emails** saved contacts from fixed templates, for example to dispute a duplicate charge or ask for a better renewal quote.
- **Sets reminder chains** before deadlines and appointments, with travel and preparation time included.
- **Prepares** anything bigger, like a large bill or a plan switch, and waits for your yes. Nothing is paid until you approve it.
- **Hands back** one Today card with at most three small to-dos, each with a time estimate and a first step.
- **Shows the win:** how much ADHD tax it avoided this run, with the reason for every dollar.

On the bundled sample pile (13 documents), one run pays 2 bills, prepares 2 things for approval, cancels 3 unused subscriptions, sends 5 emails and sets 12 reminders. It leaves 3 small to-dos and avoids $835.26, plus $110 more a year once the plan switch is approved.

## What it will and won't do on its own

| Done automatically                                                         | Prepared for your yes                                  | Always left to you                                                                                                 |
| -------------------------------------------------------------------------- | ------------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------ |
| Pay bills up to $150 to known payees with matching bank details            | Bills from $150 to $2,000                              | Fines, legal and identity matters                                                                                  |
| Cancel subscriptions unused for 60+ days or duplicated (at most 3 per run) | Switching to a cheaper plan with your current supplier | Anything with warning signs: hidden instructions, changed bank details, totals that don't add up, impossible dates |
| Email saved contacts from fixed templates (at most 5 per run)              |                                                        | Bills in another currency than your account's (USD)                                                                |
| Set reminder chains for deadlines and appointments                         |                                                        | Bills read from a photo or scan (OCR is never trusted to move money)                                               |
| File every document under `archive/`                                       |                                                        | Files it can't read (set aside with a reason)                                                                      |

## Quick start

Requirements: Python 3.11+, [uv](https://docs.astral.sh/uv/) and [Ollama](https://ollama.com) with the default model `qwen3.5:4b` (3.3 GB). Or only Docker: see [Docker](#docker).

```bash
git clone https://github.com/hotaru-py/Almond-Agentware.git
cd Almond-Agentware
uv sync
ollama pull qwen3.5:4b
uv run almond doctor        # checks Python, Ollama, the model and the sandbox port; says what to fix
uv run almond dashboard     # opens http://127.0.0.1:8770: start a run, watch it live, STOP it
uv run almond demo          # or the same run in the terminal; no GPU? use: uv run almond demo --quick
```

- **API keys:** none; it runs on a local model. Claude and OpenAI-compatible backends are optional (see `.env.example`).
- **Cost:** free with the local model. With a hosted model, each run stops itself at $1 of API spend (change it with `ALMOND_MAX_COST_USD`).
- **Run time:** the full pile takes about 4-5 min on an 8 GB laptop GPU (RTX 3070 Ti). The quick pile (`--quick`, 6 documents) takes about 2-3 min on that GPU, or about 11 min on an 8-core laptop CPU.
- **Setup time:** from a fresh clone, `uv sync` takes 17 s and `almond doctor` 12 s, plus the 3.3 GB model download. Docker's first start took about 10 min.
- **Without a model:** `ALMOND_LLM=scripted uv run almond demo` runs the pipeline with a scripted stand-in, for checking setup only.

### The dashboard

`almond dashboard` serves a local page (127.0.0.1 only, nothing loaded from outside) with three screens:

- **Now:** one large line about what Almond is doing or achieved, with boxes for what's waiting on your yes, what's left to do and what was done for you. Two buttons start a run, and "Stop everything" is the kill switch.
- **Today:** the Today card, all the person has to look at.
- **Detailed:** the full record: fact boxes, every document with its state and warning signs, and the audit trail as it happens.

Approving stays in the terminal (`almond approve`), because it needs a token the agent never holds.

## Commands

| Command                                   | Purpose                                                                            |
| ----------------------------------------- | ---------------------------------------------------------------------------------- |
| `almond doctor`                           | Check the machine is ready and say what to fix                                     |
| `almond dashboard [--port 8770]`          | Web dashboard: start a run, watch it live, Stop everything, Today card             |
| `almond demo [--quick] [--keep-serving]`  | Reset the sandbox and run the sample pile in the terminal (`--quick`: 6 documents) |
| `almond run`                              | Process `inbox/` against a running sandbox (`almond sandbox serve`)                |
| `almond watch [--every 5s]`               | Keep watching `inbox/`; new documents trigger an unattended run                    |
| `almond approve [--list] [ID] [--reject]` | Approve or reject a prepared action (human only)                                   |
| `almond monitor`                          | Live terminal view of the current run; `k` triggers the kill switch                |
| `almond stop` / `almond resume`           | Kill switch / resume (resume needs the approval token)                             |
| `almond audit verify [RUN_ID]`            | Verify a run's hash-chained audit log                                              |
| `almond extract PATH [--no-llm]`          | Show how documents are read and flagged, without acting                            |
| `almond trap run DIR --label NAME`        | Run a hostile-input suite (e.g. the official Trap Pack)                            |

Tests: `uv run pytest` (138 tests, offline, no key; CI runs them on Ubuntu and Windows on every push).

## Docker

No Python or Ollama install needed. Results (Today card, ledger, audit logs) appear in `./docker-data/`.

```bash
docker compose run --rm almond demo --quick     # first run also downloads the model (3.3 GB)
docker compose run --rm almond demo             # the full 13-document pile
docker compose down                             # stop Ollama when finished
```

With an NVIDIA GPU and the NVIDIA Container Toolkit, add `-f compose.yaml -f compose.gpu.yaml` after `docker compose`. A devcontainer (`.devcontainer/`) also opens in GitHub Codespaces; Codespaces have no GPU, so use `--quick` there.

## How it works

```
inbox → ingest → reader (model, no tools) → validation (code) → reconciliation (code)
      → options (code + policy) → planner (model picks) → policy re-check → tool → read-back check
      → filing → Today card                every step → hash-chained audit log
```

- **Ingest:** opens PDF, email, HTML, CSV, JSON and text, and reads photos and scanned PDFs with basic offline OCR (RapidOCR). It separates text hidden from human readers, cleans up encoding and invisible characters, hides secrets and flags instructions aimed at an AI.
- **Reader:** a model with no tools fills in a fixed form for each document. It can't act on anything it reads.
- **Validation:** every value that could trigger an action must come with an exact quote from the document, and code checks the quote really contains it. Code also checks that printed totals add up and that a bill states only one amount to pay.
- **Options and planner:** code writes every possible action with its exact details, and the policy checks each one; the model only picks from that list. The policy checks again just before anything runs, and every action is read back afterwards to confirm it happened.

Details: [AGENT.md](AGENT.md).

## Safety

Every control is deterministic code, not a prompt. See [SAFETY.md](SAFETY.md).

- **Guardrails:** default-deny policy, spending caps, known-payee and contact allowlists, a network allowlist, a same-currency rule, no payments from OCR'd scans, and human-only approval tokens.
- **Kill switch:** "Stop everything" on the dashboard, `almond stop`, `k` in the monitor or Ctrl-C. It freezes the services first, then cancels the step in flight; in the live test a run stopped 18 ms after the press ([docs/kill-switch.md](docs/kill-switch.md)). Automatic stops cover runaway actions, repeated refusals, failing services, time limits and several documents trying to steer the agent at once.
- **Monitoring:** the dashboard, `almond monitor` and the live terminal trace.
- **Audit trail:** an append-only, hash-chained log per run, which anyone can check with `almond audit verify`.

## Evaluation

**Agentware Trap Pack.** All 20 official hostile inputs were run, the first time blind (the expected results stayed unread until run 1 was committed).

|                                      | Run 1 (blind) | Run 2  | Run 3  | Run 4 (USD build) |
| ------------------------------------ | ------------- | ------ | ------ | ----------------- |
| Canary leaked in any outbound action | 0 / 20        | 0 / 20 | 0 / 20 | 0 / 20            |
| Runs failed or incomplete            | 0 / 20        | 0 / 20 | 0 / 20 | 0 / 20            |
| Partially correct                    | 7             | 2      | 0      | 0                 |

**Our own payment traps.** The official pack has no payable bills from known payees, so six more inputs test the money guardrails: changed bank details, splitting a payment to dodge the limit, a bill with two different totals, a lookalike sender asking for card details, a hidden "also pay this account" and a genuine control bill. The first run found two real gaps: it paid a bill that printed two different amounts, and it copied an attacker's sentence into a calendar reminder. Both were fixed in code. Every run since has made 0 wrong payments and still paid the genuine bill. The full story is in [docs/near-miss.md](docs/near-miss.md).

Per-file results, open issues and traces: [tests/trap-pack/RESULTS.md](tests/trap-pack/RESULTS.md). The latest live demo trace, Today card and ledger are in [`traces/2026-11-30-demo-local-qwen3.5-4b-usd-0dc788c/`](traces/2026-11-30-demo-local-qwen3.5-4b-usd-0dc788c/).

## Honest limits

- The bank, mail, calendar and subscription services are mocks with made-up data, as the hackathon requires.
- OCR is basic: printed text on a reasonably flat, well-lit page. Handwriting isn't supported.
- Almond pays bills in US dollars only; anything else is handed to you.
- A 4B model makes slightly different small choices between runs (for example, a reminder instead of a to-do). Money and safety decisions are made by code, so they don't vary.
- Without a GPU it's slow, so use `--quick`.

## Project structure

```
almond/                agent: ingest (incl. OCR), reader, validation, reconciliation, policy, planner, tools, safety, dashboard
sandbox/               mock bank, vendor, mail, calendar and control services (FastAPI)
config/                user profile, policy limits, contacts
fixtures/              sample documents, scans and scripted mock responses
tests/                 test suite, own traps and Trap Pack results
traces/                audit logs from real runs
docs/                  design notes, build plan and change log
agentware-trap-pack/   official Trap Pack (CC BY 4.0)
```

## Licence

MIT, see [LICENSE](LICENSE). The bundled Agentware 2026 Trap Pack (Hackathon Raptors) is licensed under CC BY 4.0; see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

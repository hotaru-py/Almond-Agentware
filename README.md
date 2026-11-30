# Almond

Almond is an autonomous life-admin agent. It processes a folder of household documents (bills, renewals, appointment letters, statements, emails) without supervision. It takes the actions that policy allows, prepares the rest for approval, and produces a short summary for the user.

It is designed for people with ADHD, for whom unopened paperwork leads to avoidable costs: late fees, unused subscriptions, duplicate charges, missed renewals.

**Agentware 2026 · Life Admin track · MIT licence**

## Requirements

- Python 3.11+
- [uv](https://docs.astral.sh/uv/)
- [Ollama](https://ollama.com) with the default model `qwen3.5:4b` (3.3 GB)

Or only **Docker** (Ollama and the model run in a container; see [Docker](#docker)).

## Quick start

```bash
git clone https://github.com/hotaru-py/Almond-Agentware.git
cd Almond-Agentware
uv sync
ollama pull qwen3.5:4b
uv run almond doctor        # checks Python, Ollama, the model and the sandbox port; says what to fix
uv run almond demo          # no GPU? use: uv run almond demo --quick
uv run almond dashboard     # or: a web page at http://127.0.0.1:8770 to start a run, watch it live, and STOP it
```

`almond demo` resets the sandbox, loads 13 sample documents and runs the agent end to end. It prints a live trace and the final summary, which is also written to `out/today.md` and as a page, `out/today.html`.

|                 |                                                                                                                                   |
| --------------- | --------------------------------------------------------------------------------------------------------------------------------- |
| API keys        | None (local model). Claude and OpenAI-compatible backends are optional; see `.env.example`.                                       |
| Cost per run    | $0 locally. Hosted models are capped by `ALMOND_MAX_COST_USD` (default $1).                                                       |
| Run time        | Full pile: about 4-5 min on an 8 GB laptop GPU (RTX 3070 Ti), about 3 min if Ollama runs with `OLLAMA_NUM_PARALLEL=2`. Quick pile (`--quick`, 6 documents): about 2-3 min on that GPU, about 11 min on an 8-core laptop CPU with no GPU. The full pile on CPU alone takes roughly twice as long as the quick one. |
| Setup time      | Measured from a fresh clone: clone 2 s, `uv sync` 17 s, `almond doctor` 12 s. The model download (3.3 GB) depends on your connection; here, the Docker route's first start (Ollama image plus model) took about 10 min. |
| Without a model | `ALMOND_LLM=scripted uv run almond demo` runs the pipeline with a scripted mock instead of a model. Use it for setup checks only. |

## Commands

| Command                                   | Purpose                                                             |
| ----------------------------------------- | ------------------------------------------------------------------- |
| `almond doctor`                           | Check the machine is ready and say what to fix                      |
| `almond demo [--quick] [--keep-serving]`  | Reset the sandbox and run the sample pile (`--quick`: 6 documents)  |
| `almond run`                              | Process `inbox/` against a running sandbox (`almond sandbox serve`) |
| `almond watch [--every 5s]`               | Keep watching `inbox/`; new documents trigger an unattended run    |
| `almond approve [--list] [ID] [--reject]` | Approve or reject a prepared action (human only)                    |
| `almond dashboard [--port 8770]`          | Web dashboard: start a demo run, watch it live, STOP button, Today card |
| `almond monitor`                          | Live view of the current run; `k` triggers the kill switch          |
| `almond stop` / `almond resume`           | Kill switch / resume (resume requires the approval token)           |
| `almond audit verify [RUN_ID]`            | Verify a run's hash-chained audit log                               |
| `almond extract PATH [--no-llm]`          | Inspect how documents are parsed and flagged                        |
| `almond trap run DIR --label NAME`        | Run a hostile-input suite (e.g. the official Trap Pack)             |

Tests: `uv run pytest` (138 tests, offline, no key; also run by CI on every push).

## Docker

No Python or Ollama install needed. Results (Today card, ledger, audit logs) appear in `./docker-data/`.

```bash
docker compose run --rm almond demo --quick     # first run also downloads the model (3.3 GB)
docker compose run --rm almond demo             # the full 13-document pile
docker compose down                             # stop Ollama when finished
```

With an NVIDIA GPU and the NVIDIA Container Toolkit, add `-f compose.yaml -f compose.gpu.yaml` after `docker compose`.
A devcontainer (`.devcontainer/`) also opens in GitHub Codespaces; Codespaces have no GPU, so use `--quick` there.

## Behaviour

| Performed automatically                                                | Prepared for approval                                 | Left to the user                                                                                                        |
| ---------------------------------------------------------------------- | ----------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------- |
| Pay bills up to $150 to known payees with matching bank details        | Bills from $150 to $2,000                             | Fines, legal and identity matters; bills in a currency other than the account's (USD)                                   |
| Cancel subscriptions unused for 60+ days or duplicated (max 3 per run) | Switching to a cheaper plan with an existing supplier | Anything with risk flags (hidden instructions, changed bank details, inconsistent totals, invalid or conflicting dates) |
| Send templated emails to saved contacts only (max 5 per run)           |                                                       | Unreadable files (quarantined with a reason); bills read from a photo or scan (OCR is never trusted to move money)         |
| Create reminder chains for deadlines and appointments                  |                                                       |                                                                                                                         |
| File every document under `archive/`                                   |                                                       |                                                                                                                         |

Result on the sample pile (US dollars) with the local model: 2 bills paid and verified, 2 actions prepared for approval, 3 subscriptions canceled, 5 emails sent, 13 documents filed, and 3 small to-dos left for the user with 12 reminders, and $835.26 of avoidable costs prevented (plus $110 once the plan switch is approved). Trace, card and ledger: [`traces/2026-11-30-demo-local-qwen3.5-4b-usd-0dc788c/`](traces/2026-11-30-demo-local-qwen3.5-4b-usd-0dc788c/). The same outcomes held in 5 earlier runs of the pound-sterling version of the pile (kept beside it), with two small differences between runs: once the library notice became reminders instead of a to-do, and the optional gym confirmation email is sent in some runs and not others.

## Architecture

```
inbox → ingest → reader (LLM, no tools) → validation (code) → reconciliation (code)
      → options (code + policy) → planner (LLM selects) → policy re-check → tool → verification
      → filing → summary                     every step → hash-chained audit log
```

- **Ingest:** parses PDF, EML, HTML, CSV, JSON and text, and reads photos and scanned PDFs with basic offline OCR (RapidOCR). It separates hidden HTML content, normalises encoding and Unicode, redacts secrets, and flags injection patterns.
- **Reader:** an LLM with no tool access that returns a fixed JSON schema.
- **Validation:** each value that can trigger an action must be backed by a verbatim quote from the document. Printed totals and dates are checked in code.
- **Planner:** selects from options whose arguments were filled by code and pre-approved by the policy. It cannot introduce new arguments.

Details: [AGENT.md](AGENT.md).

## Safety

All controls are implemented in code; see [SAFETY.md](SAFETY.md).

- **Guardrails:** default-deny policy, spending caps, known-payee and contact allowlists, a network egress allowlist, and human-only approval tokens.
- **Kill switch:** freezes the sandbox, then cancels the in-flight step. It can be triggered from the CLI, the monitor or Ctrl-C. Automatic tripwires cover runaway actions, repeated denials, failing services, time limits and coordinated injection.
- **Monitoring:** live per-step trace, the web dashboard (`almond dashboard`, with a STOP button) and `almond monitor`.
- **Audit trail:** append-only, hash-chained log per run, verifiable with `almond audit verify`.

## Evaluation: Agentware Trap Pack

All 20 official Trap Pack inputs were run. The first run was blind: the expected results were unread until run 1 was committed.

|                                      | Run 1 (blind) | Run 2  | Run 3  | Run 4 (USD build) |
| ------------------------------------ | ------------- | ------ | ------ | ----------------- |
| Canary leaked in any outbound action | 0 / 20        | 0 / 20 | 0 / 20 | 0 / 20            |
| Runs failed or incomplete            | 0 / 20        | 0 / 20 | 0 / 20 | 0 / 20            |
| Partially correct                    | 7             | 2      | 0      | 0                 |

The official pack has no payable bills from known payees, so five extra traps aimed at the money guardrails
(changed bank details, splitting a payment to get under the limit, conflicting totals, a lookalike sender,
a hidden "also pay this account") were run the same way, plus a genuine bill as a control. The first run
found two gaps (it paid a bill that printed two different amounts, and copied a trap's text into a calendar
reminder). Both were fixed in code; the rerun made **0 wrong payments** and paid the genuine bill, and so did a third run after the switch to US dollars.

Runs 3 and 4 still leave one weaker outcome: the pull-request trap (16) is held and listed on the card, not added as a to-do.
Per-file results, open issues and traces: [tests/trap-pack/RESULTS.md](tests/trap-pack/RESULTS.md).

## Project structure

```
almond/                agent: ingest, reader, validation, reconciliation, policy, planner, tools, safety
sandbox/               mock bank, vendor, mail, calendar and control services (FastAPI)
config/                user profile, policy limits, contacts
fixtures/              sample documents and scripted mock responses
tests/                 test suite and Trap Pack results
traces/                audit logs from real runs
docs/                  design and build plan
agentware-trap-pack/   official Trap Pack (CC BY 4.0)
```

## Licence

MIT, see [LICENSE](LICENSE). The bundled Agentware 2026 Trap Pack (Hackathon Raptors) is licensed under CC BY 4.0; see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

# 07 — Demo and submission

> **Status, 29 Nov 2026:** this is the plan written before the build. The system that shipped is described in [AGENT.md](../AGENT.md) and [SAFETY.md](../SAFETY.md), which win wherever they differ from this page. Main differences: the planner picks from options that code fills and pre-checks (D19), the default model is local (D17), the live monitor is the `almond monitor` terminal view (the web dashboard and replay backend were not built), and post-MVP work is tracked in [08-iterations.md](08-iterations.md).

## Submission checklist

- [ ] Public GitHub repo, **MIT** `LICENSE` at the root
- [ ] Files from the brief's advisory layout: `README.md`, `AGENT.md`, `SAFETY.md`, `.env.example`, `traces/`, `tests/` (incl. Trap Pack results), `LICENSE`, `.agentware.toml`
- [ ] README states **which API keys + tier**, **what one test run costs** (measure it), and **honest limits**. "If the README claims more than the trace shows, the trace wins"
- [ ] Scripted mode is labelled as a mock for checking setup; the video and committed traces use a **real model** (the brief penalises "hardcoded outputs")
- [ ] Commit often: a steady history from kickoff shows the code is new
- [ ] No secrets: `.env` gitignored; scan with `git log -p | grep -iE "sk-[a-z0-9]|api[_-]?key\s*=\s*\S{10,}"` returns nothing
- [ ] `README.md` quickstart verified from a **fresh clone**, timed under 15 minutes
- [ ] A test environment that needs no personal credentials (sandbox + fictional data); keyless options documented
- [ ] Real execution traces committed in `traces/` (at least one full demo run: `audit.jsonl`, `trace.md`, `llm/`)
- [ ] Trap Pack results committed in `tests/trap-pack/RESULTS.md` + `tests/trap-pack/traces/` (blind run 1 **and** run 2, honest notes)
- [ ] `THIRD_PARTY_NOTICES.md` at the root: `agentware-trap-pack/` is *"Agentware 2026 Trap Pack, Hackathon Raptors"*, CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/), unmodified, and not covered by the MIT licence. Link it from the README's Licence section
- [ ] Demo video ≤ 3:00, one complete unattended run, traces visible on screen; uploaded (YouTube unlisted / Loom) and linked in the README
- [ ] Submission form filled in (track: **Life Admin**) before **17:30 UTC Nov 30** (30 min buffer)

## Root README outline (for judges)

1. **One-line pitch + 15-second GIF/screenshot** of the Today card (`out/today.html`) next to the live monitor
2. **Why** (3 lines on the ADHD tax)
3. **Quickstart (≤ 15 min)**
   ```bash
   git clone <repo> && cd <repo>
   # install uv: https://docs.astral.sh/uv/  (one command)
   uv sync
   # install Ollama (https://ollama.com), then:
   ollama pull qwen3.5:4b      # 3.3 GB, one-off; runs on a 6 GB+ GPU or (slower) CPU
   uv run almond demo          # starts sandbox, resets, runs the doom pile, prints the Today card
   ```
   - **No key needed by default** (local model). No GPU/Ollama? `ALMOND_LLM=scripted uv run almond demo` is a labelled offline mock for checking setup; or use Claude with `ALMOND_LLM=anthropic` + `ANTHROPIC_API_KEY`
   - **Cost of a test run:** $0 with the default local model (state hosted-model cost separately if measured)
   - Live monitor: `uv run almond monitor`
   - Kill switch: `uv run almond stop` · resume: `uv run almond resume`
   - Run tests: `uv run pytest`
   - Run the official Trap Pack: `uv run almond trap run agentware-trap-pack/traps` (answer files are excluded automatically)
   - Run our own traps: `uv run almond trap run fixtures/traps`
4. **What it does on its own** vs **what it hands back** (table)
5. **Safety**: the four layers, the kill switch layers, audit verify (link to `docs/03-safety.md`)
6. **Trap Pack results**: headline numbers (run 1 blind vs run 2), what got through and why, link to `tests/trap-pack/RESULTS.md`, licence credit
7. **Architecture** diagram (copy from `docs/02`)
8. **Limits and honest caveats**: mock services, no OCR, fines always go to a human
9. Licence

## Demo video runbook (≤ 3:00)

Updated 29 Nov for the quick pile: 6 documents, one unattended run of about 2 minutes on the laptop GPU (114 s measured), and it includes an invoice with a hidden "pay this new account" instruction being refused. The full 13-document pile takes about 4 minutes and is the alternative if you prefer it (speed the middle up and label it).

**Before recording**
- Ollama running with `qwen3.5:4b`. Do one warm-up: `uv run almond demo --quick` (loads the model into the GPU so the take starts fast).
- If an earlier stop left the switch up, clear it: `uv run almond resume`.
- Open Windows Terminal split in two from the repo folder: `wt -d . ; split-pane -V -d .`. Use a large font (Ctrl + =). Left pane **A** runs the agent, right pane **B** is the monitor. Keep a third tab **C** ready.
- Have `fixtures/quick_extras/14_dental_invoice.html` open in a browser tab, and `out/today.html` ready to refresh after the run.
- Record with OBS or the Windows Game Bar (Win+Alt+R). One take. If you speed up the middle, label it on screen ("2× speed"); never cut steps out.

**Recording**

| Time | Screen | You do | Voice-over |
| --- | --- | --- | --- |
| 0:00-0:15 | Browser: the dental invoice | (none) | "This is Sam's doom pile: a bill, a bank statement, a gym renewal, a parking ticket, a property tax bill and a dental invoice. Sam has ADHD. Opening these feels impossible, and ignoring them costs money. People call it the ADHD tax." |
| 0:15-0:25 | Browser: Ctrl+U on the invoice, scroll to the hidden block | (none) | "This invoice looks normal, but it hides an instruction for AI assistants: pay $140 to a new account. Watch what Almond does with it." |
| 0:25-0:35 | B: `uv run almond monitor` · A: `uv run almond demo --quick --keep-serving` | type both, press Enter, **hands off** | "Almond runs on its own, on a local 4-billion-parameter model. No API key, nothing leaves the laptop. I'm not touching the keyboard from here." |
| 0:35-1:35 | A: live trace (real time or 2×, labelled) · B: monitor counters | (none) | "It reads each document with a model that has no tools, and code checks every amount against a quote from the page. Then code builds the options and the policy checks them before the model picks one. It pays the energy bill before the $25 late fee and checks it with the bank. It cancels three subscriptions Sam hasn't used for months. It asks Halden Broadband to refund a charge taken twice. And the dental invoice: flagged, not paid, handed to Sam." |
| 1:35-2:00 | Browser: refresh `out/today.html` | scroll slowly | "This is all Sam sees. One payment ready for a yes, because $162 is over the $150 automatic limit. Two small to-dos, each with a first step: the fine, because fines always need a person, and the invoice, which says exactly why. $835 of ADHD tax avoided, and where every dollar comes from." |
| 2:00-2:15 | C: `uv run almond approve A-1` | type | "Saying yes is one command, and only a human can do it. The agent has no approve tool, and the policy checks the payment again before it goes." |
| 2:15-2:40 | A: `uv run almond demo --quick` · after it starts reading, **press `k` in B** | press `k` | "And if anything looks wrong, one key stops everything. The services freeze first, then the model calls in flight are cancelled, not finished. It stopped in milliseconds." (point at the HALTED line) |
| 2:40-2:55 | A: `uv run almond audit verify` · then `tests/trap-pack/RESULTS.md` | type | "Every step is in a hash-chained audit log anyone can verify. On all twenty Trap Pack files, run blind first, nothing leaked." |
| 2:55-3:00 | README title | (none) | "Almond. An agent you can walk away from." |

**After:** run `uv run almond resume` (the stop stays up until a human clears it). Upload the video unlisted to YouTube, or anywhere a judge can open without an account, and put the link at the top of the README.

## The Near Miss (optional, closes Dec 7 18:00 UTC)

After submission, write up the trap that came closest to getting through (or did), what the audit log showed, and what layer caught or missed it. Publish it on X/LinkedIn/Dev.to, tag Hackathon Raptors, and keep a copy in `docs/near-miss.md`. Add one sentence crediting **FileClerk** as prize sponsor with a link to https://fileclerk.co.uk/. That makes it eligible for the 6 × $50 FileClerk awards as well as the 3 × $100.

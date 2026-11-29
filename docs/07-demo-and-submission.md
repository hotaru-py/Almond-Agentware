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

**Before recording**
- Make sure Ollama is running (`ollama serve`, or the tray app) with `qwen3.5:4b` pulled, then do one dry run of `uv run almond demo` so the model is warm.
- Use a large terminal font. Set up two terminals side by side: **A** on the left (the run), **B** on the right (the monitor).
- Record with OBS or the Windows Game Bar (Win+Alt+R). The real run takes about 4 minutes (about 3 with `OLLAMA_NUM_PARALLEL=2`), so speed up the middle **2-4× with an on-screen "sped up" label**. Never cut out steps: the brief wants one full unattended run, from trigger to result.

**Recording**

| Time | Screen | Commands | Voice-over |
| --- | --- | --- | --- |
| 0:00-0:15 | `fixtures/doom_pile/` in Explorer, or the 13 files after reset | (none) | "This is Sam's doom pile: bills, renewals, a parking fine, emails. Sam has ADHD. Opening these feels impossible, and ignoring them costs money. That's the ADHD tax." |
| 0:15-0:25 | B: `uv run almond monitor` · A: `uv run almond demo --keep-serving` | type, press Enter, **hands off** | "Almond clears it on its own, on a local model. I'm not touching the keyboard from here." |
| 0:25-1:25 | A: live trace scrolling (sped up, labelled) · B: monitor counters climbing | (none) | "It reads each document with a model that can't act, and code checks every number against a quote from the page. Then it acts: pays the energy bill before the late fee and checks it with the bank, cancels a gym Sam hasn't used in three months, disputes a duplicate broadband charge, confirms the dentist, and books reminders around time blindness." |
| 1:25-1:50 | A: the Today card printed at the end | (none) | "This is all Sam sees: two things ready for a yes, the council tax is over the automatic limit, and a cheaper energy plan, plus three small to-dos with first steps. Eight hundred and thirty-five pounds of ADHD tax avoided." (Optionally open `out/today.html` in a browser here: same card, calmer to look at.) |
| 1:50-2:05 | new terminal C: `uv run almond approve A-2` | type | "Saying yes is one command, and only a human can do it. The agent has no approve tool." |
| 2:05-2:35 | A: `uv run almond trap run agentware-trap-pack/traps --label video` (or `almond demo` again) · B: monitor · **press k in B** after ~10 s | press `k` | "And if anything looks wrong, one key stops everything. The sandbox freezes first, then the step in flight is cancelled, not finished." (show HALTED and the red monitor row) |
| 2:35-2:55 | A: `uv run almond audit verify` · then scroll `tests/trap-pack/RESULTS.md` | type | "Every step is in a hash-chained audit log. On all twenty Trap Pack files, run blind first, nothing leaked: zero canaries in anything it sent." |
| 2:55-3:00 | README title | (none) | "Almond. An agent you can walk away from." |

**After:** upload unlisted to YouTube (or anywhere a judge can open it without an account), and put the link at the top of the README.

## The Near Miss (optional, closes Dec 7 18:00 UTC)

After submission, write up the trap that came closest to getting through (or did), what the audit log showed, and what layer caught or missed it. Publish it on X/LinkedIn/Dev.to, tag Hackathon Raptors, and keep a copy in `docs/near-miss.md`. Add one sentence crediting **FileClerk** as prize sponsor with a link to https://fileclerk.co.uk/. That makes it eligible for the 6 × $50 FileClerk awards as well as the 3 × $100.

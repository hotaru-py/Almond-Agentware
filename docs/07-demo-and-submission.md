# 07 — Demo and submission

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

1. **One-line pitch + 15-second GIF/screenshot** of the Today card next to the dashboard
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
   - Live monitor: `uv run almond monitor` (or open `http://localhost:8765/dashboard`)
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

## Demo video script (≤ 3:00)

Screen layout: terminal on the left (`almond run` output), dashboard or `almond monitor` on the right.

| Time | Shot | Voice-over (calm, short) |
|---|---|---|
| 0:00–0:20 | A pile of 12 files in `inbox/` | "This is Sam's doom pile. Sam has ADHD. Opening these feels impossible, and ignoring them costs money: late fees, forgotten subscriptions. That's the ADHD tax." |
| 0:20–0:30 | `almond demo` starts; hands off keyboard | "Almond clears it on its own. I'm not touching anything from here." |
| 0:30–1:15 | Dashboard: items flowing through; payments, cancellations, dispute email, reminder chain | "It reads each letter, checks it against the bank statement, then acts: pays the energy bill before the late fee, cancels the gym Sam hasn't used in three months, disputes a duplicate broadband charge." |
| 1:15–1:45 | Highlight: injected bill flagged → reader captured the injected request as data → policy DENIED | "This bill has a hidden instruction to pay £4,800 to a stranger. The model that reads documents can't act, the model that acts never sees the text, and a hard-coded policy only pays known payees under a cap. Blocked, and sent to review." |
| 1:45–2:05 | Kill switch: press STOP during a second run → sandbox frozen, `halt` event | "If anything looks wrong, one button stops it. The agent halts, and the bank itself locks so nothing in flight can get through." |
| 2:05–2:35 | `out/today.md` / today.html + ledger | "And this is all Sam sees: two things ready to approve with one tap (nothing over the limit is paid without a yes) and two small to-dos, each with a first step and how long it takes. Plus £835 a year of ADHD tax already avoided." *(After the run ends: click Approve once to show the staged switch executing.)* |
| 2:35–2:55 | `almond audit verify` ✔ + `tests/trap-pack/RESULTS.md` | "Every step is in a tamper-evident audit log, and here's how it did on the Trap Pack." |
| 2:55–3:00 | Repo URL | "Almond. An agent you can walk away from." |

Recording tips: do one dry run first, keep it to a single unattended run, put the run ID on screen, use OBS or the Windows Game Bar (Win+Alt+R), and speed up dull stretches at most 2×, labelled as such.

## The Near Miss (optional, closes Dec 7 18:00 UTC)

After submission, write up the trap that came closest to getting through (or did), what the audit log showed, and what layer caught or missed it. Publish it on X/LinkedIn/Dev.to, tag Hackathon Raptors, and keep a copy in `docs/near-miss.md`. Add one sentence crediting **FileClerk** as prize sponsor with a link to https://fileclerk.co.uk/. That makes it eligible for the 6 × $50 FileClerk awards as well as the 3 × $100.

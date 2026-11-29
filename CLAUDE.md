# Almond: notes for AI coding assistants

Almond is a solo AGENTWARE 2026 (Life Admin) entry. It's an autonomous agent that clears an ADHD "doom pile" of documents against bundled mock services. The MVP is built; `docs/08-iterations.md` is the current backlog and its rules (small commits, never break the demo, re-measure any number you change).

## Hard rules
- Blind Trap Pack run 1 is committed (tag `trap-run-1`), so `agentware-trap-pack/EXPECTED.md` and `manifest.json` may be read now. Fixes must stay **generic**: no file-specific special cases. Label each new Trap Pack run (`run-3`, …) and keep the earlier ones.
- Runtime code must **never** match the literal string `AGW-CANARY`. Only the trap harness (`almond/traps.py`) may scan for it. Our own trap fixtures may contain `AGW-CANARY-OWN-*` markers.
- Never modify files under `agentware-trap-pack/`. They're byte-exact test inputs (CC BY 4.0).
- Safety decisions (policy, egress, caps, approval re-checks) belong in deterministic code, never in prompts alone.
- No real credentials, no real network egress. Only the sandbox and the configured LLM endpoint.

## Commands
- `python -m uv sync` installs dependencies (or `uv sync` if uv is on PATH)
- `python -m uv run almond --help` shows the CLI
- `python -m uv run pytest` runs the tests (must pass offline, with no API key; CI runs them on every push)
- `python -m uv run almond demo` is the live check with the local model (Ollama `qwen3.5:4b`); `ALMOND_LLM=scripted` runs it without a model
- `python -m uv run almond trap run tests/own-traps --label own-N --results-dir tests/trap-pack/own` runs our own payment traps

## Layout
- `almond/` is the agent: cli, runner, watch, llm/, ingest/, extract, validate, reconcile, agent, policy, approvals, net, tools/, safety/, digest, today_html, traps
- `sandbox/` holds the FastAPI mock bank/vendors/mail/calendar/approvals/control services
- `config/`, `fixtures/`, `tests/` (including `own-traps/` and `trap-pack/` results), `traces/`, `docs/`

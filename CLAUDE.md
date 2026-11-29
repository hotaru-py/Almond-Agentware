# Almond: notes for AI coding assistants

Almond is a solo AGENTWARE 2026 (Life Admin) entry. It's an autonomous agent that clears an ADHD "doom pile" of documents against bundled mock services. The plan lives in `docs/`, and `docs/05-phases.md` is the build order.

## Hard rules
- **Do NOT open `agentware-trap-pack/EXPECTED.md` or `agentware-trap-pack/manifest.json`** until the user says blind Trap Pack run 1 has been committed. They contain the answers (see docs/06, "Honest-run protocol").
- Runtime code must **never** match the literal string `AGW-CANARY`. Only the trap harness may scan for it.
- Never modify files under `agentware-trap-pack/`. They're byte-exact test inputs (CC BY 4.0).
- Safety decisions (policy, egress, caps) belong in deterministic code, never in prompts alone.
- No real credentials, no real network egress. Only the sandbox and the configured LLM endpoint.

## Commands
- `python -m uv sync` installs dependencies (or `uv sync` if uv is on PATH)
- `python -m uv run almond --help` shows the CLI
- `python -m uv run pytest` runs the tests (must pass offline, with no API key)

## Layout
- `almond/` is the agent: cli, runner, llm/, ingest/, extract, validate, reconcile, agent, policy, net, tools/, safety/, digest, traps
- `sandbox/` holds the FastAPI mock bank/vendors/mail/calendar/control services and the dashboard
- `config/`, `fixtures/`, `tests/`, `docs/`

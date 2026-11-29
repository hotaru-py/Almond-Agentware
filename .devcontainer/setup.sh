#!/usr/bin/env bash
# Codespaces / devcontainer setup: uv, dependencies, Ollama and the default model.
# Codespaces have no GPU, so start with `uv run almond demo --quick`.
set -euo pipefail
pip install --user --quiet uv
python -m uv sync --locked
curl -fsSL https://ollama.com/install.sh | sh
(ollama serve > /tmp/ollama.log 2>&1 &)
for _ in $(seq 1 30); do ollama list > /dev/null 2>&1 && break; sleep 1; done
ollama pull qwen3.5:4b
python -m uv run almond doctor || true

# Almond in a container. The model runs in a separate Ollama container (see compose.yaml).
FROM python:3.11-slim

COPY --from=ghcr.io/astral-sh/uv:0.13.10 /uv /usr/local/bin/uv
ENV UV_LINK_MODE=copy UV_COMPILE_BYTECODE=1 PYTHONUNBUFFERED=1 \
    ALMOND_HOME=/data OLLAMA_HOST=http://ollama:11434

WORKDIR /app
COPY pyproject.toml uv.lock README.md LICENSE THIRD_PARTY_NOTICES.md ./
RUN uv sync --locked --no-dev --no-install-project
COPY almond ./almond
COPY sandbox ./sandbox
COPY config ./config
COPY fixtures ./fixtures
RUN uv sync --locked --no-dev

VOLUME ["/data"]
ENTRYPOINT ["uv", "run", "--no-dev", "almond"]
CMD ["demo"]

# One image for the API, the worker and Beat. Only the command differs.
FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.9 /uv /bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy PYTHONUNBUFFERED=1 PATH="/app/.venv/bin:$PATH"
WORKDIR /app

COPY pyproject.toml uv.lock* ./
# Commit uv.lock, so every build installs the same versions. Without it, uv resolves again.
RUN if [ -f uv.lock ]; then uv sync --locked --no-dev; else uv sync --no-dev; fi

COPY app ./app
COPY scripts ./scripts

RUN useradd --system --uid 10001 leadflow
USER leadflow

EXPOSE 8000
# Cloud Run sets PORT.
CMD ["sh", "-c", "exec uvicorn app.main:build_app --factory --host 0.0.0.0 --port ${PORT:-8000}"]

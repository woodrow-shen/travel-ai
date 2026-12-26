FROM python:3.12-slim AS base

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

COPY pyproject.toml ./
COPY app/ ./app/
RUN uv pip install --system .

COPY alembic.ini ./
COPY alembic/ ./alembic/

FROM base AS development
RUN uv pip install --system ".[dev]"
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--reload"]

FROM base AS production
# Safe by default: production refuses to start with the public default secrets
ENV ENV=production DEBUG=false
# Railway sets PORT and sends its health checks there
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 4"]

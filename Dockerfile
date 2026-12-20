# Stage 1: build wheels / install dependencies
FROM python:3.12-slim AS builder

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /build

COPY pyproject.toml ./
COPY src ./src

RUN python -m venv /opt/venv \
    && /opt/venv/bin/pip install --upgrade pip \
    && /opt/venv/bin/pip install .

# Stage 2: minimal non-root runtime
FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH"

RUN groupadd --system appuser && useradd --system --gid appuser --create-home appuser

WORKDIR /app

COPY --from=builder /opt/venv /opt/venv
COPY src ./src
COPY data/seed.sql ./data/seed.sql
COPY scripts/seed_db.py ./scripts/seed_db.py

RUN python scripts/seed_db.py && chown -R appuser:appuser /app

USER appuser

EXPOSE 8000

CMD ["uvicorn", "nl2sql_agent.main:app", "--host", "0.0.0.0", "--port", "8000"]

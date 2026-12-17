# Phase 0 skeleton image - no secrets baked in
FROM python:3.11-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/src \
    MODE=PAPER \
    ENABLE_LIVE_ORDERS=false

RUN useradd --create-home --uid 10001 appuser

COPY pyproject.toml README.md ./
COPY config ./config
COPY src ./src

# Install package metadata / runtime deps without baking secrets
RUN pip install --no-cache-dir -e . && \
    chown -R appuser:appuser /app

USER appuser

# Default: Phase 0 banner entry (no trading loop)
CMD ["python", "-m", "trading_bot.main"]

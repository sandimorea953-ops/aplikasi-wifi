# ==============================================================================
# BiConnect FastAPI Backend - Multi-stage Production Containerfile
# Hardened, non-root user, optimized minimal footprint
# ==============================================================================

# Stage 1: Build virtual environment with wheels
FROM python:3.12-slim AS builder

WORKDIR /build

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    libpq-dev \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt

# Stage 2: Final minimal runtime image
FROM python:3.12-slim AS runner

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app \
    PATH="/install/bin:$PATH"

# Install runtime dependencies only
RUN apt-get update && apt-get install -y --no-install-recommends \
    libpq5 \
    curl \
    && rm -rf /var/lib/apt/lists/* \
    && useradd -u 10001 -m -s /bin/bash appuser

# Copy installed Python packages from builder stage
COPY --from=builder /install /usr/local

# Copy application source and configuration
COPY --chown=appuser:appuser alembic alembic
COPY --chown=appuser:appuser alembic.ini .
COPY --chown=appuser:appuser app app
RUN mkdir -p /app/.private && chown -R appuser:appuser /app/.private

# Switch to non-privileged user
USER appuser

EXPOSE 8000

# Healthcheck probing standard /health endpoint
HEALTHCHECK --interval=15s --timeout=3s --start-period=5s --retries=3 \
    CMD curl -f http://127.0.0.1:8000/health || exit 1

# Launch uvicorn production server
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "2", "--proxy-headers", "--forwarded-allow-ips", "*"]


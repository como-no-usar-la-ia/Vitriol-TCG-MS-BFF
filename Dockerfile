# Multi-stage build for BFF Service
FROM python:3.12-slim

# Defaults: docker-compose (context: project root). CI: --build-arg SVC=. --build-arg PKGS=vendor
ARG SVC=microservices/bff
ARG PKGS=packages

WORKDIR /app

# Install runtime dependencies and build tools
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Copy shared packages source
COPY ${PKGS}/mtcg-common/src/mtcg_common /app/mtcg_common/
COPY ${PKGS}/mtcg-common-security/src/mtcg_common_security /app/mtcg_common_security/
COPY ${PKGS}/events/src/mtcg_events /app/mtcg_events/
COPY ${PKGS}/mtcg-nats-common/src/mtcg_nats_common /app/mtcg_nats_common/
COPY ${PKGS}/mtcg-common-tests/src/mtcg_common_tests /app/mtcg_common_tests/

# Copy service source
COPY ${SVC}/src/bff_service /app/bff_service/

# Copy pyproject.toml for dependencies
COPY ${SVC}/pyproject.toml /tmp/pyproject.toml

# Install external dependencies only
# Note: uvicorn[standard] includes websockets for WebSocket support
RUN pip install --no-cache-dir fastapi uvicorn[standard] httpx pydantic pydantic-settings python-dotenv email-validator pyjwt bcrypt python-multipart "sqlalchemy[asyncio]" asyncpg redis prometheus-client structlog \
    opentelemetry-api opentelemetry-sdk opentelemetry-instrumentation-fastapi opentelemetry-instrumentation-httpx opentelemetry-exporter-otlp \
    pyroscope-io thefuzz fpdf2 openpyxl

# Set PYTHONPATH
ENV PYTHONPATH=/app

# Create non-root user
RUN useradd -m -u 1000 bff && \
    chown -R bff:bff /app

USER bff

# Health check
HEALTHCHECK --interval=30s --timeout=10s --start-period=5s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health')"

# Default command
CMD ["python", "-m", "bff_service.cli", "serve"]

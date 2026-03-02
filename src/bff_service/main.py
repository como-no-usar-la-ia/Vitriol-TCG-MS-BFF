"""Main FastAPI application for BFF Service."""

from contextlib import asynccontextmanager
from typing import AsyncGenerator

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from structlog import get_logger

from bff_service.api.middleware.websocket_compat import JWTAuthMiddlewareASGI
from bff_service.api.middleware.ip_block import IPBlockService, set_ip_block_service
from bff_service.api.middleware.payload_limit import PayloadSizeMiddleware
from bff_service.api.middleware.rate_limit import RateLimitMiddleware
from bff_service.api.middleware.request_logging import RequestLoggingMiddleware
from bff_service.api.middleware.security_headers import (
    SecurityHeadersConfig,
    SecurityHeadersMiddleware,
)
from bff_service.api.routes.aggregation import router as aggregation_router
from bff_service.api.routes.auth import router as auth_router
from bff_service.api.routes.batch import router as batch_router
from bff_service.api.routes.catalog import router as catalog_router
from bff_service.api.routes.deck import router as deck_router
from bff_service.api.routes.game import router as game_router
from bff_service.api.routes.health import router as health_router
from bff_service.api.routes.ingest import router as ingest_router
from bff_service.api.routes.library import router as library_router
from bff_service.api.routes.ocr import router as ocr_router
from bff_service.api.routes.rules import router as rules_router
from bff_service.api.routes.search import router as search_router
from bff_service.api.websocket.routes import router as websocket_router
from bff_service.config import get_settings
from bff_service.db import init_db
from bff_service.observability.tracing import init_tracing, instrument_fastapi
from mtcg_common.logging import configure_logging
from mtcg_common.metrics import (
    PrometheusASGIMiddleware,
    init_metrics,
    metrics_endpoint,
)

logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """Lifespan context manager for FastAPI app.

    Handles startup and shutdown events.
    """
    settings = get_settings()

    # Configure structured logging first (before any other logging)
    configure_logging(
        service_name="bff-service",
        environment=settings.environment if hasattr(settings, "environment") else "development",
        log_level=settings.log_level,
        json_format=True,
    )

    logger.info(
        "Starting BFF API Gateway",
        version="0.0.1",
        port=settings.api_port,
        log_level=settings.log_level,
    )

    # Initialize distributed tracing (OpenTelemetry -> Tempo)
    init_tracing(
        service_name="bff-service",
        service_version="0.1.0",
        environment=settings.environment if hasattr(settings, "environment") else "development",
    )

    # Initialize metrics
    init_metrics(
        service_name="bff-service",
        service_version="0.1.0",
        environment=settings.environment if hasattr(settings, "environment") else "development",
    )

    # Startup: Initialize database connection
    # Skip database initialization in testing mode
    import os

    is_testing = os.getenv("TESTING", "false").lower() == "true"

    # Initialize IP blocking service (skip in testing)
    if not is_testing:
        try:
            redis_url = getattr(settings, "rate_limit_redis_url", None)
            ip_block_service = IPBlockService(
                redis_url=redis_url,
                auto_block_threshold=settings.ip_block_threshold,
                auto_block_duration=settings.ip_block_duration,
            )
            set_ip_block_service(ip_block_service)
            logger.info("IP blocking service initialized")
        except Exception as e:
            logger.warning("Failed to initialize IP blocking service", error=str(e))

    # Initialize continuous profiling (Pyroscope) - skip in testing
    if not is_testing:
        pyroscope_url = os.getenv("PYROSCOPE_SERVER", "http://pyroscope:4040")
        try:
            import pyroscope
            pyroscope.configure(
                application_name="bff-service",
                server_address=pyroscope_url,
                sample_rate=100,  # 100 samples per second
                oncpu=True,  # Only CPU time
                enable_logging=False,  # Disable pyroscope internal logging
            )
            logger.info("Pyroscope continuous profiling initialized", server=pyroscope_url)
        except Exception as e:
            logger.warning("Failed to initialize Pyroscope profiling", error=str(e))

    # Database initialization
    if not is_testing:
        try:
            await init_db()
            logger.info("Database connection initialized")
        except Exception as e:
            logger.error("Failed to initialize database", error=str(e))
            raise
    else:
        logger.info("Testing mode - skipping database initialization")

    yield

    # Shutdown: Clean up connections
    if not is_testing:
        from bff_service.api.middleware.ip_block import get_ip_block_service
        from bff_service.db import close_db

        # Close IP blocking service
        ip_block_service = get_ip_block_service()
        if ip_block_service:
            await ip_block_service.close()

        await close_db()
    logger.info("Shutting down BFF API Gateway")


def create_app() -> FastAPI:
    """Create and configure FastAPI application."""
    settings = get_settings()

    app = FastAPI(
        title="Multi-TCG BFF API Gateway",
        description="Backend For Frontend API Gateway for Multi-TCG Card Collection Management",
        version="0.1.0",
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
        lifespan=lifespan,
    )

    # Prometheus metrics middleware (must be first)
    app.add_middleware(PrometheusASGIMiddleware, app_name="bff-service")

    # Payload size limiting (protects against large payload attacks)
    app.add_middleware(PayloadSizeMiddleware)

    # Security headers (applies to all responses)
    security_config = SecurityHeadersConfig.from_settings(
        settings=settings,
        environment=settings.environment if hasattr(settings, "environment") else "development"
    )
    app.add_middleware(SecurityHeadersMiddleware, config=security_config, environment=settings.environment if hasattr(settings, "environment") else "development")

    # Configure CORS
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=settings.cors_allow_credentials,
        allow_methods=settings.cors_allow_methods,
        allow_headers=settings.cors_allow_headers,
    )

    # Add rate limiting middleware (before auth to limit all requests)
    # Skips health, docs, and public endpoints
    if settings.rate_limit_enabled:
        app.add_middleware(RateLimitMiddleware)

    # Add JWT authentication middleware (WebSocket-compatible)
    # Uses ASGI middleware to properly support both HTTP and WebSocket connections
    # Skips auth for health, docs, auth endpoints, service health checks, and WebSocket
    app.add_middleware(
        JWTAuthMiddlewareASGI,
        skip_paths=[
            "/health",
            "/metrics",
            "/docs",
            "/redoc",
            "/openapi.json",
            "/api/v1/auth/register",
            "/api/v1/auth/login",
            "/api/v1/auth/refresh",
            "/api/v1/auth/logout",
            "/api/v1/ws",  # WebSocket - auth handled at endpoint level via query param token
            "/catalog/health",
            "/library/health",
            "/search/health",
            "/ocr/health",
            "/ingest/health",
            "/rules/health",
        ],
    )

    # Add request logging middleware (HTTP + WebSocket)
    # Must be AFTER JWTAuthMiddlewareASGI to access user context
    app.add_middleware(RequestLoggingMiddleware)

    # Instrument FastAPI with OpenTelemetry for automatic tracing
    instrument_fastapi(app)

    # Include routers
    app.include_router(health_router, tags=["Health"])
    app.include_router(auth_router, prefix="/api/v1/auth", tags=["Authentication"])
    app.include_router(catalog_router, prefix="/api/v1", tags=["Catalog"])
    app.include_router(deck_router, prefix="/api/v1", tags=["Decks"])
    app.include_router(game_router, prefix="/api/v1", tags=["Games"])
    app.include_router(library_router, prefix="/api/v1", tags=["Library"])
    app.include_router(search_router, prefix="/api/v1", tags=["Search"])
    app.include_router(ocr_router, prefix="/api/v1", tags=["OCR"])
    app.include_router(ingest_router, prefix="/api/v1", tags=["Ingest"])
    app.include_router(rules_router, prefix="/api/v1", tags=["Rules"])
    app.include_router(aggregation_router, prefix="/api/v1", tags=["Aggregation"])
    app.include_router(batch_router, prefix="/api/v1", tags=["Batch"])
    app.include_router(websocket_router, prefix="/api/v1", tags=["WebSocket"])

    # Metrics endpoint
    @app.get("/metrics")
    async def metrics():
        """Metrics endpoint for observability."""
        return await metrics_endpoint()

    return app


# Create app instance for import
app = create_app()

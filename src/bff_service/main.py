"""Main FastAPI application for BFF Service."""

from contextlib import asynccontextmanager
from typing import AsyncGenerator

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from structlog import get_logger

from bff_service.api.routes.health import router as health_router
from bff_service.config import get_settings

logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """Lifespan context manager for FastAPI app.

    Handles startup and shutdown events.
    """
    settings = get_settings()
    logger.info(
        "Starting BFF API Gateway",
        version="0.1.0",
        port=settings.api_port,
        log_level=settings.log_level,
    )
    # Startup: Initialize connections, etc.
    yield
    # Shutdown: Clean up connections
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

    # Configure CORS
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=settings.cors_allow_credentials,
        allow_methods=settings.cors_allow_methods,
        allow_headers=settings.cors_allow_headers,
    )

    # Include routers
    app.include_router(health_router, tags=["Health"])

    # TODO: Add more routers as we implement them
    # app.include_router(auth_router, prefix="/api/v1/auth", tags=["Auth"])
    # app.include_router(catalog_router, prefix="/api/v1/catalog", tags=["Catalog"])
    # app.include_router(library_router, prefix="/api/v1/library", tags=["Library"])

    return app


# Create app instance for import
app = create_app()

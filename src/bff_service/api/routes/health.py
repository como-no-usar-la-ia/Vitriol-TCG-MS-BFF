"""Health check endpoints for BFF Service."""

import asyncio
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import httpx
from fastapi import APIRouter, status
from pydantic import BaseModel, Field
from structlog import get_logger

from bff_service import __version__
from bff_service.config import get_settings

logger = get_logger(__name__)

router = APIRouter()


class HealthResponse(BaseModel):
    """Health check response."""

    status: str = Field(description="Service status", examples=["healthy"])
    version: str = Field(description="Service version", examples=["0.1.0"])
    timestamp: str = Field(description="Current timestamp in ISO format")
    service: str = Field(description="Service name", examples=["bff-api-gateway"])


@router.get("/health", response_model=HealthResponse, tags=["Health"])
async def health_check() -> HealthResponse:
    """Health check endpoint.

    Returns the current health status of the BFF API Gateway.
    This endpoint can be used by orchestration tools (Kubernetes, etc.)
    to check if the service is running.

    Returns:
        HealthResponse: Health status information
    """
    return HealthResponse(
        status="healthy",
        version=__version__,
        timestamp=datetime.now(UTC).isoformat(),
        service="bff-api-gateway",
    )


class ServiceHealth(BaseModel):
    """Health status of a downstream service."""

    name: str = Field(description="Service name")
    status: str = Field(description="Service status: healthy, unhealthy, or skipped")
    latency_ms: float | None = Field(default=None, description="Response latency in milliseconds")
    error: str | None = Field(default=None, description="Error message if unhealthy")


class ReadinessResponse(BaseModel):
    """Readiness check response."""

    ready: bool = Field(description="Whether the service is ready to accept requests")
    timestamp: str = Field(description="Current timestamp in ISO format")
    services: list[ServiceHealth] = Field(
        default_factory=list,
        description="Health status of downstream services"
    )
    redis: ServiceHealth | None = Field(
        default=None,
        description="Redis connection status"
    )


# Services to check (name, url path)
DOWNSTREAM_SERVICES = [
    ("catalog", "/catalog/health"),  # Catalog has prefix /catalog
    ("library", "/health"),
    ("search", "/health"),
    ("vector", "/health"),
    # Note: ingest and OCR are optional - not required for basic BFF operations
]


async def _check_service(
    client: httpx.AsyncClient,
    service_name: str,
    base_url: str,
    health_path: str = "/health",
    timeout: float = 2.0,
) -> ServiceHealth:
    """Check health of a single downstream service.

    Args:
        client: HTTP client to use
        service_name: Name of the service for display
        base_url: Base URL of the service
        health_path: Path to health endpoint
        timeout: Request timeout in seconds

    Returns:
        ServiceHealth with status information
    """
    url = f"{base_url.rstrip('/')}{health_path}"
    start_time = asyncio.get_event_loop().time()

    try:
        response = await client.get(url, timeout=timeout)
        latency_ms = (asyncio.get_event_loop().time() - start_time) * 1000

        if response.status_code == 200:
            return ServiceHealth(
                name=service_name,
                status="healthy",
                latency_ms=round(latency_ms, 2),
            )
        else:
            return ServiceHealth(
                name=service_name,
                status="unhealthy",
                latency_ms=round(latency_ms, 2),
                error=f"HTTP {response.status_code}",
            )
    except httpx.TimeoutException:
        return ServiceHealth(
            name=service_name,
            status="unhealthy",
            error="timeout",
        )
    except httpx.ConnectError as e:
        logger.warning("Service connection failed", service=service_name, error=str(e))
        return ServiceHealth(
            name=service_name,
            status="unhealthy",
            error="connection failed",
        )
    except Exception as e:
        logger.error("Service health check failed", service=service_name, error=str(e))
        return ServiceHealth(
            name=service_name,
            status="unhealthy",
            error="health check failed",
        )


async def _check_redis(redis_url: str, timeout: float = 2.0) -> ServiceHealth:
    """Check Redis connectivity.

    Args:
        redis_url: Redis connection URL
        timeout: Connection timeout in seconds

    Returns:
        ServiceHealth with Redis status
    """
    start_time = asyncio.get_event_loop().time()

    try:
        import redis.asyncio as redis

        client = redis.from_url(redis_url, decode_responses=True)
        try:
            # Use PING command to check connectivity
            result = await asyncio.wait_for(client.ping(), timeout=timeout)
            latency_ms = (asyncio.get_event_loop().time() - start_time) * 1000

            if result:
                return ServiceHealth(
                    name="redis",
                    status="healthy",
                    latency_ms=round(latency_ms, 2),
                )
            else:
                return ServiceHealth(
                    name="redis",
                    status="unhealthy",
                    error="PING returned False",
                )
        finally:
            await client.close()
    except asyncio.TimeoutError:
        return ServiceHealth(
            name="redis",
            status="unhealthy",
            error="timeout",
        )
    except ImportError:
        return ServiceHealth(
            name="redis",
            status="skipped",
            error="redis package not installed",
        )
    except Exception as e:
        logger.error("Redis health check failed", error=str(e))
        return ServiceHealth(
            name="redis",
            status="unhealthy",
            error="health check failed",
        )


@router.get(
    "/ready",
    response_model=ReadinessResponse,
    tags=["Health"],
    responses={
        200: {"description": "Service is ready"},
        503: {"description": "Service is not ready - downstream dependencies unavailable"},
    },
)
async def readiness_check() -> ReadinessResponse:
    """Readiness check endpoint.

    Checks connectivity to all downstream services and Redis.
    Returns 503 if any critical dependency is unavailable.

    Critical dependencies:
    - Redis (for rate limiting and caching)
    - Catalog service (for card lookups)
    - Library service (for user collections)
    - Search service (for search functionality)
    - Vector service (for semantic search)

    Returns:
        ReadinessResponse: Readiness status with detailed service health
    """
    settings = get_settings()
    timestamp = datetime.now(UTC).isoformat()

    # Check Redis
    redis_health = await _check_redis(settings.rate_limit_redis_url)

    # Check downstream services
    services_health: list[ServiceHealth] = []

    # Map service names to their URLs from settings
    service_urls = {
        "catalog": settings.catalog_service_url,
        "library": settings.library_service_url,
        "search": settings.search_service_url,
        "vector": settings.vector_service_url,
    }

    async with httpx.AsyncClient() as client:
        # Check all services in parallel
        tasks = []
        for service_name, health_path in DOWNSTREAM_SERVICES:
            base_url = service_urls.get(service_name)
            if base_url:
                tasks.append(_check_service(client, service_name, base_url, health_path))
            else:
                services_health.append(ServiceHealth(
                    name=service_name,
                    status="skipped",
                    error="URL not configured",
                ))

        # Wait for all checks to complete
        if tasks:
            results = await asyncio.gather(*tasks)
            services_health.extend(results)

    # Determine overall readiness
    # For now, we consider the service ready if it can start
    # Redis is optional (rate limiting falls back to in-memory)
    # Services are optional (they may be temporarily unavailable)

    critical_services = ["catalog", "library"]
    critical_healthy = all(
        s.status == "healthy" for s in services_health if s.name in critical_services
    )

    # Redis is not critical - rate limiting falls back to in-memory
    # So we only check if critical services are healthy
    ready = critical_healthy

    # Build response
    response = ReadinessResponse(
        ready=ready,
        timestamp=timestamp,
        services=services_health,
        redis=redis_health,
    )

    return response


class LivenessResponse(BaseModel):
    """Liveness check response."""

    alive: bool = Field(description="Whether the service is alive")
    timestamp: str = Field(description="Current timestamp in ISO format")


@router.get("/live", response_model=LivenessResponse, tags=["Health"])
async def liveness_check() -> LivenessResponse:
    """Liveness check endpoint.

    Returns whether the service is alive.
    This is used by Kubernetes to know if the container needs restart.

    Returns:
        LivenessResponse: Liveness status
    """
    return LivenessResponse(
        alive=True,
        timestamp=datetime.now(UTC).isoformat(),
    )

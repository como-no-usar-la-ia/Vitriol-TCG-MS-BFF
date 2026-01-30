"""Health check endpoints for BFF Service."""

from datetime import UTC, datetime

from fastapi import APIRouter
from pydantic import BaseModel, Field

from bff_service import __version__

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


class ReadinessResponse(BaseModel):
    """Readiness check response."""

    ready: bool = Field(description="Whether the service is ready")
    timestamp: str = Field(description="Current timestamp in ISO format")


@router.get("/ready", response_model=ReadinessResponse, tags=["Health"])
async def readiness_check() -> ReadinessResponse:
    """Readiness check endpoint.

    Returns whether the service is ready to accept requests.
    In Phase 1, this always returns True. In future phases,
    it will check connectivity to downstream services.

    Returns:
        ReadinessResponse: Readiness status
    """
    # TODO: In future phases, check:
    # - Connectivity to Catalog Service
    # - Connectivity to Library Service
    # - Redis connection (for rate limiting)
    return ReadinessResponse(
        ready=True,
        timestamp=datetime.now(UTC).isoformat(),
    )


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

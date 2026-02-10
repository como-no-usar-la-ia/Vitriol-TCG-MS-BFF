"""Ingest proxy routes for BFF API Gateway.

Proxies requests to the Ingest Service while propagating
tenant/user context from JWT authentication.
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Body, Depends, Query, Request
from pydantic import BaseModel, Field

from bff_service.api.dependencies import CurrentUser, AuthCurrentUser
from bff_service.services.ingest_client import IngestServiceClient

router = APIRouter()


# ================================================================================
# Request/Response Schemas
# ================================================================================


class IngestItemRequest(BaseModel):
    """Single item in ingest request."""

    raw_text: str = Field(..., min_length=1, description="Card name or OCR text")
    quantity: int = Field(1, ge=1, le=1000, description="Number of copies")
    metadata: dict | None = Field(None, description="Additional metadata")


class IngestRequest(BaseModel):
    """Request schema for card ingestion."""

    source: str = Field("paste", pattern="^(scan|csv|import|paste|api)$", description="Source of ingestion")
    tcg: str | None = Field(None, pattern="^(mtg|pokemon|yugioh)$", description="TCG type hint")
    items: list[IngestItemRequest] = Field(..., min_length=1, max_length=500, description="Items to ingest")
    idempotency_key: str | None = Field(None, max_length=100, description="Idempotency key")


class IngestResponse(BaseModel):
    """Response schema for ingest submission."""

    batch_id: UUID
    status: str
    item_count: int
    message: str


class IngestStatusResponse(BaseModel):
    """Response schema for ingestion status."""

    batch_id: UUID
    status: str
    source: str
    total_items: int
    resolved_items: int
    failed_items: int
    created_at: str
    started_at: str | None = None
    completed_at: str | None = None
    error_message: str | None = None


class IngestListResponse(BaseModel):
    """Response schema for ingestion list."""

    items: list[IngestStatusResponse] = Field(default_factory=list)
    total: int = 0
    page: int = 1
    limit: int = 50


# ================================================================================
# Endpoints
# ================================================================================


@router.post(
    "/ingest",
    response_model=IngestResponse,
    status_code=202,
    tags=["Ingest"],
    summary="Submit card ingestion",
)
async def submit_ingestion(
    request_data: IngestRequest,
    user: AuthCurrentUser,
) -> dict:
    """Submit cards for ingestion.

    Creates a new ingestion batch and publishes evt.ingest.accepted.v1
    for the Catalog Service to process.

    Args:
        request_data: Ingest request with items and metadata
        user: Authenticated user from JWT

    Returns:
        Ingest response with batch_id, status, item_count, message

    Raises:
        400: Invalid request parameters
        500: Ingest service error
    """
    client = IngestServiceClient()

    try:
        items = [
            {
                "raw_text": item.raw_text,
                "quantity": item.quantity,
                "metadata": item.metadata,
            }
            for item in request_data.items
        ]

        return await client.submit_ingestion(
            items=items,
            source=request_data.source,
            tcg=request_data.tcg,
            idempotency_key=request_data.idempotency_key,
            tenant_id=user.tenant_id,
            user_id=user.user_id,
        )
    finally:
        await client.close()


@router.get(
    "/ingest/health",
    tags=["Ingest"],
    summary="Ingest service health check",
)
async def ingest_health() -> dict:
    """Check Ingest Service health.

    Returns:
        Health status with status, service, version

    Raises:
        503: Ingest service unavailable
    """
    client = IngestServiceClient()

    try:
        return await client.health_check()
    finally:
        await client.close()


@router.get(
    "/ingest/{batch_id}",
    response_model=IngestStatusResponse,
    tags=["Ingest"],
    summary="Get ingestion batch status",
)
async def get_ingestion_status(
    batch_id: str,
    user: AuthCurrentUser,
) -> dict:
    """Get status of an ingestion batch.

    Args:
        batch_id: Batch UUID
        user: Authenticated user from JWT

    Returns:
        Batch status with batch_id, status, total_items, resolved_items,
        failed_items, created_at, started_at, completed_at, error_message

    Raises:
        403: Access denied to this batch
        404: Batch not found
        500: Ingest service error
    """
    from fastapi import HTTPException, status

    client = IngestServiceClient()

    try:
        result = await client.get_status(
            batch_id=batch_id,
            tenant_id=user.tenant_id,
            user_id=user.user_id,
        )

        if result is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Ingestion batch {batch_id} not found",
            )

        return result
    finally:
        await client.close()


@router.get(
    "/ingest",
    response_model=IngestListResponse,
    tags=["Ingest"],
    summary="List ingestion batches",
)
async def list_ingestions(
    user: AuthCurrentUser,
    page: int = Query(1, ge=1, description="Page number"),
    limit: int = Query(50, ge=1, le=100, description="Items per page"),
    status_filter: str | None = Query(None, description="Filter by status"),
) -> dict:
    """List ingestion batches for a user.

    Args:
        user: Authenticated user from JWT
        page: Page number (1-indexed)
        limit: Items per page
        status_filter: Optional status filter

    Returns:
        Batches list with items, total, page, limit

    Raises:
        400: Invalid request parameters
        500: Ingest service error
    """
    client = IngestServiceClient()

    try:
        return await client.list_batches(
            page=page,
            limit=limit,
            status_filter=status_filter,
            tenant_id=user.tenant_id,
            user_id=user.user_id,
        )
    finally:
        await client.close()


__all__ = ["router"]

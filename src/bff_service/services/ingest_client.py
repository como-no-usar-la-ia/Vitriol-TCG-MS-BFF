"""Ingest Service client.

Provides HTTP client for communicating with the Ingest Service.
Handles card ingestion submission, status tracking, and batch listing.
"""

from typing import Any
from uuid import UUID

from structlog import get_logger

from bff_service.config import get_settings
from bff_service.services.base_client import (
    BaseServiceClient,
)
from bff_service.services.base_client import (
    NotFoundError as ServiceNotFoundError,
)

logger = get_logger(__name__)


class IngestServiceClient(BaseServiceClient):
    """HTTP client for Ingest Service.

    Provides methods for:
    - Submitting card ingestion batches
    - Getting ingestion batch status
    - Listing ingestion batches
    """

    def __init__(self) -> None:
        """Initialize Ingest Service client."""
        settings = get_settings()
        super().__init__(
            base_url=settings.ingest_service_url,
            service_name="ingest",
        )

    async def submit_ingestion(
        self,
        items: list[dict[str, Any]],
        *,
        source: str = "paste",
        tcg: str | None = None,
        idempotency_key: str | None = None,
        tenant_id: UUID | str | None = None,
        user_id: UUID | str | None = None,
    ) -> dict[str, Any]:
        """Submit cards for ingestion.

        Creates a new ingestion batch and publishes evt.ingest.accepted.v1
        for the Catalog Service to process.

        Args:
            items: List of items with raw_text, quantity, metadata
            source: Source of ingestion (scan, csv, import, paste)
            tcg: TCG type hint (mtg, pokemon, yugioh)
            idempotency_key: Idempotency key for deduplication
            tenant_id: Tenant ID for multi-tenancy
            user_id: User ID for context

        Returns:
            Ingest response with batch_id, status, item_count, message

        Raises:
            BadRequestError: Invalid request parameters
            ServiceClientError: Other service errors
        """
        json_data: dict[str, Any] = {
            "source": source,
            "items": items,
        }

        if tcg:
            json_data["tcg"] = tcg
        if idempotency_key:
            json_data["idempotency_key"] = idempotency_key

        logger.info(
            "Submitting ingestion batch",
            source=source,
            item_count=len(items),
        )

        return await self.post(
            "/ingest",
            tenant_id=tenant_id,
            user_id=user_id,
            json_data=json_data,
        )

    async def get_status(
        self,
        batch_id: UUID | str,
        *,
        tenant_id: UUID | str | None = None,
        user_id: UUID | str | None = None,
    ) -> dict[str, Any] | None:
        """Get status of an ingestion batch.

        Args:
            batch_id: Batch UUID
            tenant_id: Tenant ID for multi-tenancy
            user_id: User ID for context

        Returns:
            Batch status with batch_id, status, total_items, resolved_items,
            failed_items, created_at, started_at, completed_at, error_message
            or None if not found
        """
        try:
            return await self.get(
                f"/ingest/{batch_id}",
                tenant_id=tenant_id,
                user_id=user_id,
            )
        except ServiceNotFoundError:
            return None

    async def list_batches(
        self,
        *,
        page: int = 1,
        limit: int = 50,
        status_filter: str | None = None,
        tenant_id: UUID | str | None = None,
        user_id: UUID | str | None = None,
    ) -> dict[str, Any]:
        """List ingestion batches for a user.

        Args:
            page: Page number (1-indexed)
            limit: Items per page (1-100)
            status_filter: Optional status filter
            tenant_id: Tenant ID for multi-tenancy
            user_id: User ID for context

        Returns:
            Batches list with items, total, page, limit

        Raises:
            BadRequestError: Invalid request parameters
            ServiceClientError: Other service errors
        """
        params: dict[str, Any] = {
            "page": page,
            "limit": min(limit, 100),
        }

        if status_filter:
            params["status_filter"] = status_filter

        logger.info(
            "Listing ingestion batches",
            page=page,
            limit=limit,
            status_filter=status_filter,
        )

        return await self.get(
            "/ingest",
            tenant_id=tenant_id,
            user_id=user_id,
            params=params,
        )

    async def health_check(self) -> dict[str, Any]:
        """Check Ingest Service health.

        Returns:
            Health status with status, service, version

        Raises:
            ServiceUnavailableError: Service is down
        """
        return await self.get("/health")


__all__ = ["IngestServiceClient"]

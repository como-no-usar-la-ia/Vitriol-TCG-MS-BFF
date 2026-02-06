"""Tests for Ingest Service client."""

from collections.abc import Generator
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest
from httpx import HTTPStatusError, RequestError, TimeoutException

from bff_service.services.ingest_client import IngestServiceClient
from bff_service.services.base_client import (
    BadRequestError,
    NotFoundError as ServiceNotFoundError,
    ServiceTimeoutError,
    ServiceUnavailableError,
)


@pytest.fixture
def mock_response():
    """Create a mock response."""
    response = MagicMock()
    response.status_code = 200
    response.headers = {"content-type": "application/json"}
    return response


@pytest.fixture
def ingest_client() -> IngestServiceClient:
    """Create an Ingest Service client."""
    return IngestServiceClient()


class TestIngestServiceClient:
    """Test Ingest Service client."""

    # ========================================================================
    # Submit Ingestion
    # ========================================================================

    @pytest.mark.asyncio
    async def test_submit_ingestion_success(
        self, ingest_client: IngestServiceClient
    ) -> None:
        """Test successful ingestion submission."""
        batch_id = uuid4()
        mock_response = {
            "batch_id": batch_id,
            "status": "pending",
            "item_count": 3,
            "message": "Ingestion batch accepted for processing",
        }

        items = [
            {"raw_text": "Lightning Bolt", "quantity": 1, "metadata": None},
            {"raw_text": "Black Lotus", "quantity": 1, "metadata": None},
            {"raw_text": "Ancestral Recall", "quantity": 1, "metadata": None},
        ]

        with patch.object(
            ingest_client, "_request", new=AsyncMock(return_value=mock_response)
        ):
            result = await ingest_client.submit_ingestion(items=items)

            assert result["status"] == "pending"
            assert result["item_count"] == 3

    @pytest.mark.asyncio
    async def test_submit_ingestion_with_source(
        self, ingest_client: IngestServiceClient
    ) -> None:
        """Test ingestion submission with custom source."""
        with patch.object(
            ingest_client, "_request", new=AsyncMock()
        ) as mock_request:
            mock_request.return_value = {
                "batch_id": uuid4(),
                "status": "pending",
                "item_count": 1,
                "message": "Accepted",
            }

            await ingest_client.submit_ingestion(
                items=[{"raw_text": "Lightning Bolt", "quantity": 1}],
                source="scan",
            )

            call_kwargs = mock_request.call_args.kwargs
            assert call_kwargs["json_data"]["source"] == "scan"

    @pytest.mark.asyncio
    async def test_submit_ingestion_with_tcg(
        self, ingest_client: IngestServiceClient
    ) -> None:
        """Test ingestion submission with TCG hint."""
        with patch.object(
            ingest_client, "_request", new=AsyncMock()
        ) as mock_request:
            mock_request.return_value = {
                "batch_id": uuid4(),
                "status": "pending",
                "item_count": 1,
                "message": "Accepted",
            }

            await ingest_client.submit_ingestion(
                items=[{"raw_text": "Charizard", "quantity": 1}],
                tcg="pokemon",
            )

            call_kwargs = mock_request.call_args.kwargs
            assert call_kwargs["json_data"]["tcg"] == "pokemon"

    @pytest.mark.asyncio
    async def test_submit_ingestion_with_idempotency_key(
        self, ingest_client: IngestServiceClient
    ) -> None:
        """Test ingestion submission with idempotency key."""
        with patch.object(
            ingest_client, "_request", new=AsyncMock()
        ) as mock_request:
            mock_request.return_value = {
                "batch_id": uuid4(),
                "status": "pending",
                "item_count": 1,
                "message": "Accepted",
            }

            await ingest_client.submit_ingestion(
                items=[{"raw_text": "Lightning Bolt", "quantity": 1}],
                idempotency_key="unique-key-123",
            )

            call_kwargs = mock_request.call_args.kwargs
            assert call_kwargs["json_data"]["idempotency_key"] == "unique-key-123"

    @pytest.mark.asyncio
    async def test_submit_ingestion_with_metadata(
        self, ingest_client: IngestServiceClient
    ) -> None:
        """Test ingestion submission with item metadata."""
        with patch.object(
            ingest_client, "_request", new=AsyncMock()
        ) as mock_request:
            mock_request.return_value = {
                "batch_id": uuid4(),
                "status": "pending",
                "item_count": 1,
                "message": "Accepted",
            }

            metadata = {"condition": "nm", "language": "en"}
            await ingest_client.submit_ingestion(
                items=[{"raw_text": "Lightning Bolt", "quantity": 1, "metadata": metadata}],
            )

            call_kwargs = mock_request.call_args.kwargs
            assert call_kwargs["json_data"]["items"][0]["metadata"] == metadata

    # ========================================================================
    # Get Status
    # ========================================================================

    @pytest.mark.asyncio
    async def test_get_status_success(
        self, ingest_client: IngestServiceClient
    ) -> None:
        """Test getting ingestion batch status."""
        batch_id = uuid4()
        mock_response = {
            "batch_id": batch_id,
            "status": "completed",
            "source": "paste",
            "total_items": 10,
            "resolved_items": 10,
            "failed_items": 0,
            "created_at": "2024-01-01T00:00:00Z",
            "started_at": "2024-01-01T00:00:01Z",
            "completed_at": "2024-01-01T00:00:05Z",
            "error_message": None,
        }

        with patch.object(
            ingest_client, "_request", new=AsyncMock(return_value=mock_response)
        ):
            result = await ingest_client.get_status(batch_id)

            assert result["status"] == "completed"
            assert result["resolved_items"] == 10

    @pytest.mark.asyncio
    async def test_get_status_not_found(
        self, ingest_client: IngestServiceClient
    ) -> None:
        """Test getting non-existent batch returns None."""
        with patch.object(
            ingest_client, "_request", new=AsyncMock(
                side_effect=ServiceNotFoundError("Batch not found", "ingest")
            )
        ):
            result = await ingest_client.get_status(uuid4())

            assert result is None

    # ========================================================================
    # List Batches
    # ========================================================================

    @pytest.mark.asyncio
    async def test_list_batches_success(
        self, ingest_client: IngestServiceClient
    ) -> None:
        """Test listing ingestion batches."""
        mock_response = {
            "items": [
                {
                    "batch_id": str(uuid4()),
                    "status": "completed",
                    "source": "paste",
                    "total_items": 10,
                    "resolved_items": 10,
                    "failed_items": 0,
                    "created_at": "2024-01-01T00:00:00Z",
                }
            ],
            "total": 1,
            "page": 1,
            "limit": 50,
        }

        with patch.object(
            ingest_client, "_request", new=AsyncMock(return_value=mock_response)
        ):
            result = await ingest_client.list_batches()

            assert len(result["items"]) == 1
            assert result["total"] == 1

    @pytest.mark.asyncio
    async def test_list_batches_with_pagination(
        self, ingest_client: IngestServiceClient
    ) -> None:
        """Test listing batches with pagination."""
        with patch.object(
            ingest_client, "_request", new=AsyncMock()
        ) as mock_request:
            mock_request.return_value = {"items": [], "total": 0, "page": 2, "limit": 25}

            await ingest_client.list_batches(page=2, limit=25)

            call_kwargs = mock_request.call_args.kwargs
            assert call_kwargs["params"]["page"] == 2
            assert call_kwargs["params"]["limit"] == 25

    @pytest.mark.asyncio
    async def test_list_batches_with_status_filter(
        self, ingest_client: IngestServiceClient
    ) -> None:
        """Test listing batches with status filter."""
        with patch.object(
            ingest_client, "_request", new=AsyncMock()
        ) as mock_request:
            mock_request.return_value = {"items": [], "total": 0, "page": 1, "limit": 50}

            await ingest_client.list_batches(status_filter="completed")

            call_kwargs = mock_request.call_args.kwargs
            assert call_kwargs["params"]["status_filter"] == "completed"

    @pytest.mark.asyncio
    async def test_list_batches_limit_cap(
        self, ingest_client: IngestServiceClient
    ) -> None:
        """Test that list limit is capped at 100."""
        with patch.object(
            ingest_client, "_request", new=AsyncMock()
        ) as mock_request:
            mock_request.return_value = {"items": [], "total": 0, "page": 1, "limit": 100}

            await ingest_client.list_batches(limit=200)

            call_kwargs = mock_request.call_args.kwargs
            assert call_kwargs["params"]["limit"] == 100

    # ========================================================================
    # Health Check
    # ========================================================================

    @pytest.mark.asyncio
    async def test_health_check_success(
        self, ingest_client: IngestServiceClient
    ) -> None:
        """Test successful health check."""
        with patch.object(
            ingest_client, "_request", new=AsyncMock(
                return_value={"status": "healthy", "service": "ingest-service"}
            )
        ):
            result = await ingest_client.health_check()

            assert result["status"] == "healthy"
            assert result["service"] == "ingest-service"

    # ========================================================================
    # Client Lifecycle
    # ========================================================================

    @pytest.mark.asyncio
    async def test_close_client(
        self, ingest_client: IngestServiceClient
    ) -> None:
        """Test closing the HTTP client."""
        mock_client = AsyncMock()
        ingest_client._client = mock_client

        await ingest_client.close()

        mock_client.aclose.assert_called_once()
        assert ingest_client._client is None

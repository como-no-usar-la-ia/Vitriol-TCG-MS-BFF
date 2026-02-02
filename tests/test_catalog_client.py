"""Tests for Catalog Service client."""

from collections.abc import Generator
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from httpx import HTTPStatusError, RequestError, TimeoutException

from bff_service.services.catalog_client import CatalogServiceClient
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
def catalog_client() -> CatalogServiceClient:
    """Create a Catalog Service client."""
    return CatalogServiceClient()


class TestCatalogServiceClient:
    """Test Catalog Service client."""

    # ========================================================================
    # Search Cards
    # ========================================================================

    @pytest.mark.asyncio
    async def test_search_cards_success(
        self, catalog_client: CatalogServiceClient, mock_response: MagicMock
    ) -> None:
        """Test successful card search."""
        mock_response.json.return_value = [
            {
                "id": "550e8400-e29b-41d4-a716-446655440000",
                "canonical_name": "Lightning Bolt",
                "set_code": "lea",
                "collector_number": "235",
                "rarity": "common",
                "type_line": "Instant",
                "image_uri": "https://cards.scryfall.io/large/...",
            }
        ]

        mock_client = AsyncMock()
        mock_client.request.return_value = mock_response

        with patch.object(catalog_client, "_get_client", return_value=mock_client):
            result = await catalog_client.search_cards(name="Lightning Bolt")

            assert len(result) == 1
            assert result[0]["canonical_name"] == "Lightning Bolt"

    @pytest.mark.asyncio
    async def test_search_cards_with_filters(
        self, catalog_client: CatalogServiceClient
    ) -> None:
        """Test card search with set filter."""
        with patch.object(
            catalog_client, "_request", new=AsyncMock()
        ) as mock_request:
            mock_request.return_value = []

            await catalog_client.search_cards(
                name="Lightning", set_code="lea", limit=20
            )

            mock_request.assert_called_once()
            call_kwargs = mock_request.call_args.kwargs
            assert call_kwargs["params"]["name"] == "Lightning"
            assert call_kwargs["params"]["set_code"] == "lea"
            assert call_kwargs["params"]["limit"] == 20

    @pytest.mark.asyncio
    async def test_search_cards_limit_cap(
        self, catalog_client: CatalogServiceClient
    ) -> None:
        """Test that search limit is capped at 100."""
        with patch.object(
            catalog_client, "_request", new=AsyncMock()
        ) as mock_request:
            mock_request.return_value = []

            await catalog_client.search_cards(limit=200)

            call_kwargs = mock_request.call_args.kwargs
            assert call_kwargs["params"]["limit"] == 100

    # ========================================================================
    # Resolve Card
    # ========================================================================

    @pytest.mark.asyncio
    async def test_resolve_card_success(
        self, catalog_client: CatalogServiceClient
    ) -> None:
        """Test successful card resolution."""
        mock_response = {
            "found": True,
            "candidates": [
                {
                    "id": "550e8400-e29b-41d4-a716-446655440000",
                    "canonical_name": "Lightning Bolt",
                }
            ],
        }

        with patch.object(
            catalog_client, "_request", new=AsyncMock(return_value=mock_response)
        ):
            result = await catalog_client.resolve_card("Lightning Bolt")

            assert result["found"] is True
            assert len(result["candidates"]) == 1

    @pytest.mark.asyncio
    async def test_resolve_card_with_set(
        self, catalog_client: CatalogServiceClient
    ) -> None:
        """Test card resolution with set filter."""
        with patch.object(
            catalog_client, "_request", new=AsyncMock()
        ) as mock_request:
            mock_request.return_value = {"found": False, "candidates": []}

            await catalog_client.resolve_card("Lightning Bolt", set_code="lea")

            call_kwargs = mock_request.call_args.kwargs
            assert call_kwargs["json_data"]["raw_text"] == "Lightning Bolt"
            assert call_kwargs["json_data"]["set_code"] == "lea"

    # ========================================================================
    # Get Card by ID
    # ========================================================================

    @pytest.mark.asyncio
    async def test_get_card_by_id_success(
        self, catalog_client: CatalogServiceClient
    ) -> None:
        """Test getting card by ID."""
        card_data = {
            "id": "550e8400-e29b-41d4-a716-446655440000",
            "canonical_name": "Lightning Bolt",
        }

        with patch.object(
            catalog_client, "_request", new=AsyncMock(return_value=card_data)
        ):
            result = await catalog_client.get_card_by_id("550e8400-e29b-41d4-a716-446655440000")

            assert result["canonical_name"] == "Lightning Bolt"

    @pytest.mark.asyncio
    async def test_get_card_by_id_not_found(
        self, catalog_client: CatalogServiceClient
    ) -> None:
        """Test getting non-existent card returns None."""
        with patch.object(
            catalog_client, "_request", new=AsyncMock(side_effect=ServiceNotFoundError("Card not found", "catalog"))
        ):
            result = await catalog_client.get_card_by_id("nonexistent-id")

            assert result is None

    # ========================================================================
    # Import Catalog
    # ========================================================================

    @pytest.mark.asyncio
    async def test_import_catalog_success(
        self, catalog_client: CatalogServiceClient
    ) -> None:
        """Test successful catalog import."""
        import_result = {
            "status": "completed",
            "created": 18500,
            "updated": 0,
            "errors": 0,
            "total_processed": 18500,
        }

        with patch.object(
            catalog_client, "_request", new=AsyncMock(return_value=import_result)
        ):
            result = await catalog_client.import_catalog()

            assert result["status"] == "completed"
            assert result["created"] == 18500

    @pytest.mark.asyncio
    async def test_import_catalog_incremental(
        self, catalog_client: CatalogServiceClient
    ) -> None:
        """Test incremental catalog import."""
        with patch.object(
            catalog_client, "_request", new=AsyncMock()
        ) as mock_request:
            mock_request.return_value = {"status": "completed", "created": 100}

            await catalog_client.import_catalog(full_import=False)

            call_kwargs = mock_request.call_args.kwargs
            assert call_kwargs["json_data"]["game_code"] == "mtg"
            assert call_kwargs["json_data"]["full_import"] is False

    # ========================================================================
    # Health Check
    # ========================================================================

    @pytest.mark.asyncio
    async def test_health_check_success(
        self, catalog_client: CatalogServiceClient
    ) -> None:
        """Test successful health check."""
        with patch.object(
            catalog_client, "_request", new=AsyncMock(return_value={"status": "healthy"})
        ):
            result = await catalog_client.health_check()

            assert result["status"] == "healthy"

    # ========================================================================
    # Client Lifecycle
    # ========================================================================

    @pytest.mark.asyncio
    async def test_close_client(self, catalog_client: CatalogServiceClient) -> None:
        """Test closing the HTTP client."""
        mock_client = AsyncMock()
        catalog_client._client = mock_client

        await catalog_client.close()

        mock_client.aclose.assert_called_once()
        assert catalog_client._client is None

"""Tests for Library Service client."""

from collections.abc import Generator
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bff_service.services.library_client import LibraryServiceClient
from bff_service.services.base_client import (
    BadRequestError,
    NotFoundError as ServiceNotFoundError,
)


@pytest.fixture
def library_client() -> LibraryServiceClient:
    """Create a Library Service client."""
    return LibraryServiceClient()


class TestLibraryServiceClient:
    """Test Library Service client."""

    # ========================================================================
    # List Items
    # ========================================================================

    @pytest.mark.asyncio
    async def test_list_items_default(
        self, library_client: LibraryServiceClient
    ) -> None:
        """Test listing items with default parameters."""
        mock_response = {
            "items": [
                {
                    "id": "item-1",
                    "card_name": "Lightning Bolt",
                    "quantity": 4,
                }
            ],
            "total": 150,
            "page": 1,
            "limit": 50,
        }

        with patch.object(
            library_client, "_request", new=AsyncMock(return_value=mock_response)
        ) as mock_request:
            result = await library_client.list_items()

            assert result["total"] == 150
            assert len(result["items"]) == 1
            mock_request.assert_called_once()
            call_kwargs = mock_request.call_args.kwargs
            assert call_kwargs["params"]["page"] == 1
            assert call_kwargs["params"]["limit"] == 50

    @pytest.mark.asyncio
    async def test_list_items_with_filters(
        self, library_client: LibraryServiceClient
    ) -> None:
        """Test listing items with filters."""
        with patch.object(
            library_client, "_request", new=AsyncMock(return_value={"items": [], "total": 0})
        ) as mock_request:
            await library_client.list_items(
                page=2,
                limit=25,
                search="Lightning",
                set_code="dmu",
                colors="U,B",
                min_price=1.0,
                max_price=10.0,
                is_foil=True,
            )

            call_kwargs = mock_request.call_args.kwargs
            params = call_kwargs["params"]
            assert params["page"] == 2
            assert params["limit"] == 25
            assert params["search"] == "Lightning"
            assert params["set_code"] == "dmu"
            assert params["colors"] == "U,B"
            assert params["min_price"] == "1.0"
            assert params["max_price"] == "10.0"
            assert params["is_foil"] == "true"

    @pytest.mark.asyncio
    async def test_list_items_limit_cap(
        self, library_client: LibraryServiceClient
    ) -> None:
        """Test that list limit is capped at 100."""
        with patch.object(
            library_client, "_request", new=AsyncMock(return_value={"items": [], "total": 0})
        ) as mock_request:
            await library_client.list_items(limit=200)

            call_kwargs = mock_request.call_args.kwargs
            assert call_kwargs["params"]["limit"] == 100

    # ========================================================================
    # Get Item
    # ========================================================================

    @pytest.mark.asyncio
    async def test_get_item_success(
        self, library_client: LibraryServiceClient
    ) -> None:
        """Test getting an item by ID."""
        item_data = {
            "id": "item-1",
            "card_name": "Lightning Bolt",
            "quantity": 4,
            "condition": "near_mint",
        }

        with patch.object(
            library_client, "_request", new=AsyncMock(return_value=item_data)
        ):
            result = await library_client.get_item("item-1")

            assert result["card_name"] == "Lightning Bolt"

    # ========================================================================
    # Add Item
    # ========================================================================

    @pytest.mark.asyncio
    async def test_add_item_minimal(
        self, library_client: LibraryServiceClient
    ) -> None:
        """Test adding an item with minimal data."""
        created_item = {"id": "new-item", "card_name": "Lightning Bolt"}

        with patch.object(
            library_client, "_request", new=AsyncMock(return_value=created_item)
        ) as mock_request:
            result = await library_client.add_item(
                catalog_card_id="scryfall-abc123",
                quantity=4,
            )

            call_kwargs = mock_request.call_args.kwargs
            json_data = call_kwargs["json_data"]
            assert json_data["catalog_card_id"] == "scryfall-abc123"
            assert json_data["quantity"] == 4
            assert json_data["condition"] == "near_mint"
            assert json_data["language"] == "en"
            assert json_data["is_foil"] is False
            assert "location_id" not in json_data

    @pytest.mark.asyncio
    async def test_add_item_full(
        self, library_client: LibraryServiceClient
    ) -> None:
        """Test adding an item with all parameters."""
        with patch.object(
            library_client, "_request", new=AsyncMock(return_value={"id": "new-item"})
        ) as mock_request:
            await library_client.add_item(
                catalog_card_id="scryfall-abc123",
                quantity=4,
                condition="mint",
                language="es",
                is_foil=True,
                location_id="loc-1",
            )

            call_kwargs = mock_request.call_args.kwargs
            json_data = call_kwargs["json_data"]
            assert json_data["condition"] == "mint"
            assert json_data["language"] == "es"
            assert json_data["is_foil"] is True
            assert json_data["location_id"] == "loc-1"

    # ========================================================================
    # Update Item
    # ========================================================================

    @pytest.mark.asyncio
    async def test_update_item_partial(
        self, library_client: LibraryServiceClient
    ) -> None:
        """Test updating an item with partial data."""
        with patch.object(
            library_client, "_request", new=AsyncMock(return_value={"id": "item-1"})
        ) as mock_request:
            await library_client.update_item("item-1", quantity=8)

            call_kwargs = mock_request.call_args.kwargs
            json_data = call_kwargs["json_data"]
            assert json_data["quantity"] == 8
            assert "condition" not in json_data

    @pytest.mark.asyncio
    async def test_update_item_with_location(
        self, library_client: LibraryServiceClient
    ) -> None:
        """Test updating item with location."""
        with patch.object(
            library_client, "_request", new=AsyncMock(return_value={"id": "item-1"})
        ) as mock_request:
            await library_client.update_item("item-1", location_id="loc-2")

            call_kwargs = mock_request.call_args.kwargs
            assert call_kwargs["json_data"]["location_id"] == "loc-2"

    @pytest.mark.asyncio
    async def test_update_item_remove_location(
        self, library_client: LibraryServiceClient
    ) -> None:
        """Test removing item location (set to None)."""
        with patch.object(
            library_client, "_request", new=AsyncMock(return_value={"id": "item-1"})
        ) as mock_request:
            await library_client.update_item("item-1", location_id=None)

            call_kwargs = mock_request.call_args.kwargs
            # When location_id is explicitly None, it's included as null to clear the location
            assert call_kwargs["json_data"]["location_id"] is None

    # ========================================================================
    # Delete Item
    # ========================================================================

    @pytest.mark.asyncio
    async def test_delete_item_success(
        self, library_client: LibraryServiceClient
    ) -> None:
        """Test deleting an item."""
        with patch.object(
            library_client, "_request", new=AsyncMock(return_value=None)
        ):
            await library_client.delete_item("item-1")

    # ========================================================================
    # Move Item
    # ========================================================================

    @pytest.mark.asyncio
    async def test_move_item_to_location(
        self, library_client: LibraryServiceClient
    ) -> None:
        """Test moving an item to a location."""
        with patch.object(
            library_client, "_request", new=AsyncMock(return_value={"id": "item-1"})
        ) as mock_request:
            await library_client.move_item("item-1", location_id="loc-1")

            call_kwargs = mock_request.call_args.kwargs
            assert call_kwargs["json_data"]["location_id"] == "loc-1"

    @pytest.mark.asyncio
    async def test_move_item_unlocate(
        self, library_client: LibraryServiceClient
    ) -> None:
        """Test moving an item out of any location."""
        with patch.object(
            library_client, "_request", new=AsyncMock(return_value={"id": "item-1"})
        ) as mock_request:
            await library_client.move_item("item-1", location_id=None)

            call_kwargs = mock_request.call_args.kwargs
            assert call_kwargs["json_data"] == {}

    # ========================================================================
    # List Locations
    # ========================================================================

    @pytest.mark.asyncio
    async def test_list_locations_success(
        self, library_client: LibraryServiceClient
    ) -> None:
        """Test listing locations."""
        with patch.object(
            library_client, "_request",
            new=AsyncMock(
                return_value=[
                    {"id": "loc-1", "name": "Binder 1", "item_count": 50},
                    {"id": "loc-2", "name": "Box A", "item_count": 100},
                ]
            )
        ):
            result = await library_client.list_locations()

            assert len(result) == 2
            assert result[0]["name"] == "Binder 1"

    # ========================================================================
    # Create Location
    # ========================================================================

    @pytest.mark.asyncio
    async def test_create_location_minimal(
        self, library_client: LibraryServiceClient
    ) -> None:
        """Test creating a location with minimal data."""
        with patch.object(
            library_client, "_request", new=AsyncMock(return_value={"id": "new-loc"})
        ) as mock_request:
            await library_client.create_location(
                name="Binder 1",
                location_type="binder",
            )

            call_kwargs = mock_request.call_args.kwargs
            json_data = call_kwargs["json_data"]
            assert json_data["name"] == "Binder 1"
            assert json_data["location_type"] == "binder"
            assert "description" not in json_data

    @pytest.mark.asyncio
    async def test_create_location_with_description(
        self, library_client: LibraryServiceClient
    ) -> None:
        """Test creating a location with description."""
        with patch.object(
            library_client, "_request", new=AsyncMock(return_value={"id": "new-loc"})
        ) as mock_request:
            await library_client.create_location(
                name="Binder 1",
                location_type="binder",
                description="Red deck",
            )

            call_kwargs = mock_request.call_args.kwargs
            assert call_kwargs["json_data"]["description"] == "Red deck"

    # ========================================================================
    # Get Location
    # ========================================================================

    @pytest.mark.asyncio
    async def test_get_location_success(
        self, library_client: LibraryServiceClient
    ) -> None:
        """Test getting a location."""
        with patch.object(
            library_client, "_request",
            new=AsyncMock(return_value={"id": "loc-1", "name": "Binder 1"})
        ):
            result = await library_client.get_location("loc-1")

            assert result["name"] == "Binder 1"

    # ========================================================================
    # Update Location
    # ========================================================================

    @pytest.mark.asyncio
    async def test_update_location_partial(
        self, library_client: LibraryServiceClient
    ) -> None:
        """Test updating a location partially."""
        with patch.object(
            library_client, "_request", new=AsyncMock(return_value={"id": "loc-1"})
        ) as mock_request:
            await library_client.update_location("loc-1", name="New Name")

            call_kwargs = mock_request.call_args.kwargs
            json_data = call_kwargs["json_data"]
            assert json_data["name"] == "New Name"
            assert "location_type" not in json_data

    # ========================================================================
    # Delete Location
    # ========================================================================

    @pytest.mark.asyncio
    async def test_delete_location_success(
        self, library_client: LibraryServiceClient
    ) -> None:
        """Test deleting a location."""
        with patch.object(
            library_client, "_request", new=AsyncMock(return_value=None)
        ):
            await library_client.delete_location("loc-1")

    # ========================================================================
    # Get Location Items
    # ========================================================================

    @pytest.mark.asyncio
    async def test_get_location_items_success(
        self, library_client: LibraryServiceClient
    ) -> None:
        """Test getting items in a location."""
        with patch.object(
            library_client, "_request",
            new=AsyncMock(return_value={"items": [], "total": 0})
        ) as mock_request:
            await library_client.get_location_items("loc-1", page=2, limit=25)

            call_kwargs = mock_request.call_args.kwargs
            assert call_kwargs["params"]["page"] == 2
            assert call_kwargs["params"]["limit"] == 25

    # ========================================================================
    # Get Location Stats
    # ========================================================================

    @pytest.mark.asyncio
    async def test_get_location_stats_success(
        self, library_client: LibraryServiceClient
    ) -> None:
        """Test getting location statistics."""
        with patch.object(
            library_client, "_request",
            new=AsyncMock(return_value={"total_items": 50, "total_cards": 200})
        ):
            result = await library_client.get_location_stats("loc-1")

            assert result["total_items"] == 50

    # ========================================================================
    # Get Stats
    # ========================================================================

    @pytest.mark.asyncio
    async def test_get_stats_success(
        self, library_client: LibraryServiceClient
    ) -> None:
        """Test getting library statistics."""
        with patch.object(
            library_client, "_request",
            new=AsyncMock(return_value={"total_items": 100, "total_cards": 450})
        ):
            result = await library_client.get_stats()

            assert result["total_items"] == 100
            assert result["total_cards"] == 450

    @pytest.mark.asyncio
    async def test_get_stats_includes_timeline(
        self, library_client: LibraryServiceClient
    ) -> None:
        """collection_timeline se propaga cuando el library service lo devuelve."""
        timeline = [{"month": "2025-01", "cards_added": 10}, {"month": "2025-02", "cards_added": 5}]
        with patch.object(
            library_client, "_request",
            new=AsyncMock(return_value={
                "total_items": 20,
                "total_cards": 15,
                "foil_items": 2,
                "collection_timeline": timeline,
            })
        ):
            result = await library_client.get_stats()

            assert result["collection_timeline"] == timeline
            assert result["collection_timeline"][0]["month"] == "2025-01"
            assert result["collection_timeline"][0]["cards_added"] == 10

    # ========================================================================
    # Health Check
    # ========================================================================

    @pytest.mark.asyncio
    async def test_health_check_success(
        self, library_client: LibraryServiceClient
    ) -> None:
        """Test successful health check."""
        with patch.object(
            library_client, "_request", new=AsyncMock(return_value={"status": "healthy"})
        ):
            result = await library_client.health_check()

            assert result["status"] == "healthy"

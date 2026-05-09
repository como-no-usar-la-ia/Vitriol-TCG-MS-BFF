"""Tests for library proxy routes."""

from collections.abc import Generator
from datetime import timezone
from unittest.mock import AsyncMock, MagicMock, patch
import uuid

import pytest
from fastapi.testclient import TestClient

from bff_service.main import create_app
from bff_service.api.dependencies import CurrentUser, get_current_user


@pytest.fixture
def test_app() -> Generator:
    """Create test app."""
    app = create_app()
    yield app


@pytest.fixture
def client(test_app, mock_user) -> Generator[TestClient, None, None]:
    """Create test client with auth bypass."""
    async def override_get_current_user():
        return mock_user

    test_app.dependency_overrides[get_current_user] = override_get_current_user

    with TestClient(test_app) as tc:
        yield tc

    test_app.dependency_overrides.clear()


class TestLibraryProxyRoutes:
    """Test library proxy routes."""

    # ========================================================================
    # List Items
    # ========================================================================

    @pytest.mark.asyncio
    async def test_list_items_default(self, client: TestClient) -> None:
        """Test listing library items with default parameters."""
        from datetime import datetime
        mock_response = {
            "items": [
                {
                    "id": "item-1",
                    "catalog_card_id": "scryfall-abc123",
                    "card_name": "Lightning Bolt",
                    "quantity": 4,
                    "condition": "near_mint",
                    "language": "en",
                    "is_foil": False,
                    "location_id": None,
                    "location_name": None,
                    "created_at": datetime.now(timezone.utc).isoformat(),
                    "updated_at": datetime.now(timezone.utc).isoformat(),
                }
            ],
            "total": 150,
            "page": 1,
            "limit": 50,
        }

        with patch(
            "bff_service.services.library_client.LibraryServiceClient.list_items",
            new=AsyncMock(return_value=mock_response),
        ):
            response = client.get("/api/v1/library/items")

            assert response.status_code == 200
            data = response.json()
            assert data["total"] == 150
            assert len(data["items"]) == 1

    @pytest.mark.asyncio
    async def test_list_items_with_filters(self, client: TestClient) -> None:
        """Test listing items with filters returns proper structure."""
        mock_response = {"items": [], "total": 0, "page": 1, "limit": 25}

        with patch(
            "bff_service.services.library_client.LibraryServiceClient.list_items",
            new=AsyncMock(return_value=mock_response),
        ):
            response = client.get(
                "/api/v1/library/items?set_code=dmu&colors=U,B&min_price=1.00"
            )

            assert response.status_code == 200
            data = response.json()
            assert data["total"] == 0
            assert data["items"] == []
            assert "page" in data
            assert "limit" in data

    # ========================================================================
    # Add Item
    # ========================================================================

    @pytest.mark.asyncio
    async def test_add_item_success(self, client: TestClient) -> None:
        """Test adding a library item."""
        from datetime import datetime
        mock_item = {
            "id": "new-item",
            "catalog_card_id": "scryfall-abc123",
            "card_name": "Lightning Bolt",
            "quantity": 4,
            "condition": "near_mint",
            "language": "en",
            "is_foil": False,
            "location_id": None,
            "location_name": None,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }

        with patch(
            "bff_service.services.library_client.LibraryServiceClient.add_item",
            new=AsyncMock(return_value=mock_item),
        ):
            response = client.post(
                "/api/v1/library/items",
                json={
                    "catalog_card_id": "scryfall-abc123",
                    "quantity": 4,
                },
            )

            assert response.status_code == 201
            data = response.json()
            assert data["card_name"] == "Lightning Bolt"

    # ========================================================================
    # Update Item
    # ========================================================================

    @pytest.mark.asyncio
    async def test_update_item_success(self, client: TestClient) -> None:
        """Test updating a library item."""
        from datetime import datetime
        mock_item = {
            "id": "item-1",
            "catalog_card_id": "scryfall-abc123",
            "card_name": "Lightning Bolt",
            "quantity": 8,
            "condition": "near_mint",
            "language": "en",
            "is_foil": False,
            "location_id": None,
            "location_name": None,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }

        with patch(
            "bff_service.services.library_client.LibraryServiceClient.update_item",
            new=AsyncMock(return_value=mock_item),
        ):
            response = client.put(
                "/api/v1/library/items/item-1",
                json={"quantity": 8},
            )

            assert response.status_code == 200
            data = response.json()
            assert data["quantity"] == 8

    # ========================================================================
    # Delete Item
    # ========================================================================

    @pytest.mark.asyncio
    async def test_delete_item_success(self, client: TestClient) -> None:
        """Test deleting a library item."""
        with patch(
            "bff_service.services.library_client.LibraryServiceClient.delete_item",
            new=AsyncMock(return_value=None),
        ):
            response = client.delete("/api/v1/library/items/item-1")

            assert response.status_code == 204

    # ========================================================================
    # Move Item
    # ========================================================================

    @pytest.mark.asyncio
    async def test_move_item_success(self, client: TestClient) -> None:
        """Test moving item to location with body validation."""
        from datetime import datetime
        mock_item = {
            "id": "item-1",
            "catalog_card_id": "scryfall-abc123",
            "card_name": "Lightning Bolt",
            "quantity": 4,
            "condition": "near_mint",
            "language": "en",
            "is_foil": False,
            "location_id": "loc-1",
            "location_name": "Binder 1",
            "created_at": datetime.now(timezone.utc).isoformat(),
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }

        with patch(
            "bff_service.services.library_client.LibraryServiceClient.move_item",
            new=AsyncMock(return_value=mock_item),
        ):
            response = client.put(
                "/api/v1/library/items/item-1/location",
                json={"location_id": "loc-1"},
            )

            assert response.status_code == 200
            data = response.json()
            assert data["location_id"] == "loc-1"
            assert data["location_name"] == "Binder 1"
            assert data["id"] == "item-1"

    # ========================================================================
    # Locations
    # ========================================================================

    @pytest.mark.asyncio
    async def test_list_locations_success(self, client: TestClient) -> None:
        """Test listing library locations."""
        from datetime import datetime
        now = datetime.now(timezone.utc).isoformat()
        mock_locations = [
            {
                "id": "loc-1",
                "name": "Binder 1",
                "location_type": "binder",
                "description": None,
                "item_count": 50,
                "created_at": now,
                "updated_at": now,
            },
            {
                "id": "loc-2",
                "name": "Box A",
                "location_type": "box",
                "description": None,
                "item_count": 100,
                "created_at": now,
                "updated_at": now,
            },
        ]

        with patch(
            "bff_service.services.library_client.LibraryServiceClient.list_locations",
            new=AsyncMock(return_value=mock_locations),
        ):
            response = client.get("/api/v1/library/locations")

            assert response.status_code == 200
            data = response.json()
            assert len(data) == 2

    @pytest.mark.asyncio
    async def test_create_location_success(self, client: TestClient) -> None:
        """Test creating a location."""
        from datetime import datetime
        now = datetime.now(timezone.utc).isoformat()
        mock_location = {
            "id": "new-loc",
            "name": "Binder 1",
            "location_type": "binder",
            "description": None,
            "item_count": 0,
            "created_at": now,
            "updated_at": now,
        }

        with patch(
            "bff_service.services.library_client.LibraryServiceClient.create_location",
            new=AsyncMock(return_value=mock_location),
        ):
            response = client.post(
                "/api/v1/library/locations",
                json={"name": "Binder 1", "location_type": "binder"},
            )

            assert response.status_code == 201
            data = response.json()
            assert data["name"] == "Binder 1"

    # ========================================================================
    # Statistics
    # ========================================================================

    @pytest.mark.asyncio
    async def test_get_stats_success(self, client: TestClient) -> None:
        """Test getting library statistics."""
        mock_stats = {
            "total_items": 100,
            "total_cards": 450,
            "foil_items": 15,
            "color_breakdown": {"W": 30, "U": 25},
            "type_breakdown": {"Creature": 60, "Instant": 20},
            "set_breakdown": {"Dominaria United": 40, "The Brothers' War": 30},
        }

        with patch(
            "bff_service.services.library_client.LibraryServiceClient.get_stats",
            new=AsyncMock(return_value=mock_stats),
        ):
            response = client.get("/api/v1/library/stats")

            assert response.status_code == 200
            data = response.json()
            assert data["total_items"] == 100
            assert data["set_breakdown"]["Dominaria United"] == 40

    # ========================================================================
    # Health Check
    # ========================================================================

    @pytest.mark.asyncio
    async def test_library_health_check(self, client: TestClient) -> None:
        """Test library service health check."""
        with patch(
            "bff_service.services.library_client.LibraryServiceClient.health_check",
            new=AsyncMock(return_value={"status": "healthy"}),
        ):
            response = client.get("/api/v1/library/health")

            assert response.status_code == 200
            data = response.json()
            assert data["status"] == "healthy"


__all__ = ["TestLibraryProxyRoutes"]

"""Unit tests for BFF Deck API routes."""

import uuid
from collections.abc import Generator
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

from bff_service.main import create_app
from bff_service.api.dependencies import CurrentUser, get_current_user


@pytest.fixture
def test_app():
    """Create test app."""
    app = create_app()
    yield app


@pytest.fixture
def mock_user() -> CurrentUser:
    """Create mock authenticated user."""
    return CurrentUser(
        tenant_id=str(uuid.uuid4()),
        user_id=str(uuid.uuid4()),
        email="test@example.com",
        role="user",
    )


@pytest.fixture
def client(test_app, mock_user) -> Generator[TestClient, None, None]:
    """Create test client with auth bypass."""
    async def override_get_current_user():
        return mock_user

    test_app.dependency_overrides[get_current_user] = override_get_current_user

    with TestClient(test_app) as tc:
        yield tc

    test_app.dependency_overrides.clear()


@pytest.fixture
def game_id():
    """Sample game UUID."""
    return uuid.UUID("0d1d62da-37fe-44a8-960a-75691a80db9c")


class TestDeckRoutes:
    """Tests for Deck API routes."""

    def test_create_deck_unauthorized(self, test_app):
        """Test creating deck without auth fails."""
        with TestClient(test_app) as unauth_client:
            response = unauth_client.post(
                "/api/v1/decks",
                json={
                    "name": "Test Deck",
                    "game_id": str(uuid.uuid4()),
                },
            )
            assert response.status_code == 401

    def test_create_deck_success(self, client, game_id):
        """Test successful deck creation."""
        deck_id = uuid.uuid4()
        mock_response = {
            "id": str(deck_id),
            "name": "Test Deck",
            "game_id": str(game_id),
            "format_id": None,
            "description": None,
            "location_id": None,
            "commander_id": None,
            "card_count": 0,
            "is_archived": False,
            "created_at": "2024-01-01T00:00:00Z",
            "updated_at": "2024-01-01T00:00:00Z",
        }

        with patch(
            "bff_service.services.library_client.LibraryServiceClient.create_deck",
            new_callable=AsyncMock,
        ) as mock_create:
            mock_create.return_value = mock_response

            response = client.post(
                "/api/v1/decks",
                json={
                    "name": "Test Deck",
                    "game_id": str(game_id),
                },
            )

            assert response.status_code == 200
            data = response.json()
            assert data["name"] == "Test Deck"

    def test_create_deck_validation_error(self, client):
        """Test deck creation with invalid data."""
        response = client.post(
            "/api/v1/decks",
            json={
                "name": "",  # Empty name should fail
                "game_id": str(uuid.uuid4()),
            },
        )

        assert response.status_code == 422

    def test_list_decks_success(self, client):
        """Test listing decks."""
        mock_response = {
            "items": [
                {
                    "id": str(uuid.uuid4()),
                    "name": "Deck 1",
                    "game_id": str(uuid.uuid4()),
                    "format_id": None,
                    "description": None,
                    "location_id": None,
                    "commander_id": None,
                    "card_count": 60,
                    "is_archived": False,
                    "created_at": "2024-01-01T00:00:00Z",
                    "updated_at": "2024-01-01T00:00:00Z",
                },
                {
                    "id": str(uuid.uuid4()),
                    "name": "Deck 2",
                    "game_id": str(uuid.uuid4()),
                    "format_id": None,
                    "description": None,
                    "location_id": None,
                    "commander_id": None,
                    "card_count": 40,
                    "is_archived": False,
                    "created_at": "2024-01-01T00:00:00Z",
                    "updated_at": "2024-01-01T00:00:00Z",
                },
            ],
            "total": 2,
        }

        with patch(
            "bff_service.services.library_client.LibraryServiceClient.list_decks",
            new_callable=AsyncMock,
        ) as mock_list:
            mock_list.return_value = mock_response

            response = client.get("/api/v1/decks")

            assert response.status_code == 200
            data = response.json()
            assert data["total"] == 2
            assert len(data["items"]) == 2

    def test_list_decks_with_filters(self, client, game_id):
        """Test listing decks with query filters."""
        mock_response = {"items": [], "total": 0}

        with patch(
            "bff_service.services.library_client.LibraryServiceClient.list_decks",
            new_callable=AsyncMock,
        ) as mock_list:
            mock_list.return_value = mock_response

            response = client.get(
                "/api/v1/decks",
                params={
                    "game_id": str(game_id),
                    "include_archived": True,
                },
            )

            assert response.status_code == 200
            # Verify filters were passed
            call_args = mock_list.call_args
            assert call_args[1]["game_id"] == game_id
            assert call_args[1]["include_archived"] is True

    def test_get_deck_success(self, client):
        """Test getting a specific deck."""
        deck_id = uuid.uuid4()
        mock_response = {
            "id": str(deck_id),
            "name": "Test Deck",
            "game_id": str(uuid.uuid4()),
            "card_count": 60,
            "format_id": None,
            "description": None,
            "location_id": None,
            "commander_id": None,
            "is_archived": False,
            "created_at": "2024-01-01T00:00:00Z",
            "updated_at": "2024-01-01T00:00:00Z",
        }

        with patch(
            "bff_service.services.library_client.LibraryServiceClient.get_deck",
            new_callable=AsyncMock,
        ) as mock_get:
            mock_get.return_value = mock_response

            response = client.get(f"/api/v1/decks/{deck_id}")

            assert response.status_code == 200
            data = response.json()
            assert data["id"] == str(deck_id)

    def test_update_deck_success(self, client):
        """Test updating a deck."""
        deck_id = uuid.uuid4()
        mock_response = {
            "id": str(deck_id),
            "name": "Updated Name",
            "game_id": str(uuid.uuid4()),
            "is_archived": True,
            "card_count": 60,
            "format_id": None,
            "description": None,
            "location_id": None,
            "commander_id": None,
            "created_at": "2024-01-01T00:00:00Z",
            "updated_at": "2024-01-01T00:00:00Z",
        }

        with patch(
            "bff_service.services.library_client.LibraryServiceClient.update_deck",
            new_callable=AsyncMock,
        ) as mock_update:
            mock_update.return_value = mock_response

            response = client.patch(
                f"/api/v1/decks/{deck_id}",
                json={
                    "name": "Updated Name",
                    "is_archived": True,
                },
            )

            assert response.status_code == 200
            data = response.json()
            assert data["name"] == "Updated Name"

    def test_delete_deck_success(self, client):
        """Test deleting a deck."""
        deck_id = uuid.uuid4()

        with patch(
            "bff_service.services.library_client.LibraryServiceClient.delete_deck",
            new_callable=AsyncMock,
        ) as mock_delete:
            mock_delete.return_value = None

            response = client.delete(f"/api/v1/decks/{deck_id}")

            assert response.status_code == 204

    def test_get_deck_items_success(self, client):
        """Test getting deck items."""
        deck_id = uuid.uuid4()
        mock_response = {
            "items": [
                {"id": str(uuid.uuid4()), "card_name": "Lightning Bolt", "quantity": 4},
            ],
            "total": 1,
            "page": 1,
            "limit": 50,
        }

        with patch(
            "bff_service.services.library_client.LibraryServiceClient.get_deck_items",
            new_callable=AsyncMock,
        ) as mock_items:
            mock_items.return_value = mock_response

            response = client.get(f"/api/v1/decks/{deck_id}/items")

            assert response.status_code == 200
            data = response.json()
            assert data["total"] == 1

    def test_get_deck_items_pagination(self, client):
        """Test deck items pagination."""
        deck_id = uuid.uuid4()
        mock_response = {
            "items": [],
            "total": 100,
            "page": 2,
            "limit": 25,
        }

        with patch(
            "bff_service.services.library_client.LibraryServiceClient.get_deck_items",
            new_callable=AsyncMock,
        ) as mock_items:
            mock_items.return_value = mock_response

            response = client.get(
                f"/api/v1/decks/{deck_id}/items",
                params={"page": 2, "limit": 25},
            )

            assert response.status_code == 200
            call_args = mock_items.call_args
            assert call_args[1]["page"] == 2
            assert call_args[1]["limit"] == 25

    def test_get_deck_stats_success(self, client):
        """Test getting deck statistics."""
        deck_id = uuid.uuid4()
        mock_response = {
            "deck_id": str(deck_id),
            "name": "Test Deck",
            "card_count": 60,
            "item_count": 35,
            "actual_card_count": 60,
            "location_id": None,
            "is_archived": False,
        }

        with patch(
            "bff_service.services.library_client.LibraryServiceClient.get_deck_stats",
            new_callable=AsyncMock,
        ) as mock_stats:
            mock_stats.return_value = mock_response

            response = client.get(f"/api/v1/decks/{deck_id}/stats")

            assert response.status_code == 200
            data = response.json()
            assert data["card_count"] == 60

"""Unit tests for BFF Library client Deck methods."""

import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bff_service.services.library_client import LibraryServiceClient


class TestLibraryClientDeckMethods:
    """Tests for Library client deck methods."""

    @pytest.fixture
    def client(self):
        """Create a Library client instance."""
        with patch("bff_service.services.library_client.get_settings") as mock_settings:
            mock_settings.return_value.library_service_url = "http://localhost:8002"
            return LibraryServiceClient()

    @pytest.fixture
    def tenant_id(self):
        return uuid.uuid4()

    @pytest.fixture
    def user_id(self):
        return str(uuid.uuid4())

    @pytest.fixture
    def game_id(self):
        return uuid.uuid4()

    async def test_create_deck(self, client, tenant_id, user_id, game_id):
        """Test creating a deck via client."""
        deck_id = uuid.uuid4()
        expected_response = {
            "id": str(deck_id),
            "name": "Test Deck",
            "game_id": str(game_id),
            "format_id": None,
            "description": "Test description",
            "location_id": None,
            "commander_id": None,
            "card_count": 0,
            "is_archived": False,
        }

        with patch.object(client, "post", new_callable=AsyncMock) as mock_post:
            mock_post.return_value = expected_response

            result = await client.create_deck(
                name="Test Deck",
                game_id=game_id,
                description="Test description",
                tenant_id=tenant_id,
                user_id=user_id,
            )

            mock_post.assert_called_once()
            call_args = mock_post.call_args
            assert call_args[1]["json_data"]["name"] == "Test Deck"
            assert call_args[1]["json_data"]["game_id"] == str(game_id)
            assert result == expected_response

    async def test_create_deck_with_all_options(self, client, tenant_id, user_id, game_id):
        """Test creating a deck with all optional parameters."""
        format_id = uuid.uuid4()
        location_id = uuid.uuid4()
        commander_id = uuid.uuid4()

        with patch.object(client, "post", new_callable=AsyncMock) as mock_post:
            mock_post.return_value = {"id": str(uuid.uuid4())}

            await client.create_deck(
                name="Full Deck",
                game_id=game_id,
                format_id=format_id,
                description="Full description",
                location_id=location_id,
                commander_id=commander_id,
                tenant_id=tenant_id,
                user_id=user_id,
            )

            call_args = mock_post.call_args
            json_data = call_args[1]["json_data"]
            assert json_data["format_id"] == str(format_id)
            assert json_data["description"] == "Full description"
            assert json_data["location_id"] == str(location_id)
            assert json_data["commander_id"] == str(commander_id)

    async def test_list_decks(self, client, tenant_id, user_id):
        """Test listing decks via client."""
        expected_response = {
            "items": [
                {"id": str(uuid.uuid4()), "name": "Deck 1"},
                {"id": str(uuid.uuid4()), "name": "Deck 2"},
            ],
            "total": 2,
        }

        with patch.object(client, "get", new_callable=AsyncMock) as mock_get:
            mock_get.return_value = expected_response

            result = await client.list_decks(
                tenant_id=tenant_id,
                user_id=user_id,
            )

            mock_get.assert_called_once()
            assert result == expected_response

    async def test_list_decks_with_filters(self, client, tenant_id, user_id, game_id):
        """Test listing decks with filters."""
        format_id = uuid.uuid4()

        with patch.object(client, "get", new_callable=AsyncMock) as mock_get:
            mock_get.return_value = {"items": [], "total": 0}

            await client.list_decks(
                game_id=game_id,
                format_id=format_id,
                include_archived=True,
                tenant_id=tenant_id,
                user_id=user_id,
            )

            call_args = mock_get.call_args
            params = call_args[1]["params"]
            assert params["game_id"] == str(game_id)
            assert params["format_id"] == str(format_id)
            assert params["include_archived"] == "true"

    async def test_get_deck(self, client, tenant_id, user_id):
        """Test getting a deck via client."""
        deck_id = uuid.uuid4()
        expected_response = {
            "id": str(deck_id),
            "name": "Test Deck",
            "card_count": 60,
        }

        with patch.object(client, "get", new_callable=AsyncMock) as mock_get:
            mock_get.return_value = expected_response

            result = await client.get_deck(
                deck_id=deck_id,
                tenant_id=tenant_id,
                user_id=user_id,
            )

            mock_get.assert_called_once()
            assert result == expected_response

    async def test_update_deck(self, client, tenant_id, user_id):
        """Test updating a deck via client."""
        deck_id = uuid.uuid4()
        location_id = uuid.uuid4()
        expected_response = {
            "id": str(deck_id),
            "name": "Updated Deck",
            "location_id": str(location_id),
        }

        with patch.object(client, "patch", new_callable=AsyncMock) as mock_patch:
            mock_patch.return_value = expected_response

            result = await client.update_deck(
                deck_id=deck_id,
                name="Updated Deck",
                location_id=location_id,
                is_archived=False,
                tenant_id=tenant_id,
                user_id=user_id,
            )

            mock_patch.assert_called_once()
            call_args = mock_patch.call_args
            json_data = call_args[1]["json_data"]
            assert json_data["name"] == "Updated Deck"
            assert json_data["location_id"] == str(location_id)
            assert json_data["is_archived"] is False
            assert result == expected_response

    async def test_delete_deck(self, client, tenant_id, user_id):
        """Test deleting a deck via client."""
        deck_id = uuid.uuid4()

        with patch.object(client, "delete", new_callable=AsyncMock) as mock_delete:
            mock_delete.return_value = None

            await client.delete_deck(
                deck_id=deck_id,
                tenant_id=tenant_id,
                user_id=user_id,
            )

            mock_delete.assert_called_once()
            # path is passed as first positional argument
            call_args = mock_delete.call_args
            assert f"/decks/{deck_id}" in call_args[0][0]

    async def test_get_deck_items(self, client, tenant_id, user_id):
        """Test getting deck items via client."""
        deck_id = uuid.uuid4()
        expected_response = {
            "items": [
                {"id": str(uuid.uuid4()), "card_name": "Lightning Bolt"},
            ],
            "total": 1,
            "page": 1,
            "limit": 50,
        }

        with patch.object(client, "get", new_callable=AsyncMock) as mock_get:
            mock_get.return_value = expected_response

            result = await client.get_deck_items(
                deck_id=deck_id,
                page=1,
                limit=50,
                tenant_id=tenant_id,
                user_id=user_id,
            )

            mock_get.assert_called_once()
            call_args = mock_get.call_args
            params = call_args[1]["params"]
            assert params["page"] == 1
            assert params["limit"] == 50
            assert result == expected_response

    async def test_get_deck_stats(self, client, tenant_id, user_id):
        """Test getting deck stats via client."""
        deck_id = uuid.uuid4()
        expected_response = {
            "deck_id": str(deck_id),
            "name": "Test Deck",
            "card_count": 60,
            "item_count": 45,
        }

        with patch.object(client, "get", new_callable=AsyncMock) as mock_get:
            mock_get.return_value = expected_response

            result = await client.get_deck_stats(
                deck_id=deck_id,
                tenant_id=tenant_id,
                user_id=user_id,
            )

            mock_get.assert_called_once()
            assert result == expected_response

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


# ================================================================================
# Deckbuilder Endpoint Tests
# ================================================================================


class TestDeckbuilderRoutes:
    """Tests for deckbuilder endpoints (validate, analyze, suggestions)."""

    def test_validate_deck_success(self, client):
        """Test successful deck validation."""
        deck_id = uuid.uuid4()
        mock_response = {
            "is_valid": True,
            "format_name": "Standard",
            "issues": [],
            "stats": {
                "total_cards": 60,
                "unique_cards": 30,
                "color_distribution": {"R": 20, "W": 20, "C": 20},
                "type_distribution": {"Creature": 20, "Instant": 15, "Land": 20, "Sorcery": 5},
            },
            "total_cards": 60,
            "unique_cards": 30,
            "commander": None,
        }

        with patch(
            "bff_service.services.library_client.LibraryServiceClient.validate_deck",
            new_callable=AsyncMock,
        ) as mock_validate:
            mock_validate.return_value = mock_response

            response = client.post(f"/api/v1/decks/{deck_id}/validate")

            assert response.status_code == 200
            data = response.json()
            assert data["is_valid"] is True
            assert data["format_name"] == "Standard"
            assert data["total_cards"] == 60

    def test_validate_deck_with_format_name(self, client):
        """Test deck validation with explicit format."""
        deck_id = uuid.uuid4()
        mock_response = {
            "is_valid": False,
            "format_name": "Commander",
            "issues": [
                {
                    "severity": "error",
                    "code": "MISSING_COMMANDER",
                    "message": "Commander requires a commander",
                    "details": {},
                }
            ],
            "stats": {},
            "total_cards": 99,
            "unique_cards": 99,
            "commander": None,
        }

        with patch(
            "bff_service.services.library_client.LibraryServiceClient.validate_deck",
            new_callable=AsyncMock,
        ) as mock_validate:
            mock_validate.return_value = mock_response

            response = client.post(
                f"/api/v1/decks/{deck_id}/validate",
                params={"format_name": "commander"},
            )

            assert response.status_code == 200
            data = response.json()
            assert data["is_valid"] is False
            assert data["format_name"] == "Commander"
            assert len(data["issues"]) == 1
            assert data["issues"][0]["code"] == "MISSING_COMMANDER"

    def test_validate_deck_invalid(self, client):
        """Test deck validation with multiple issues."""
        deck_id = uuid.uuid4()
        mock_response = {
            "is_valid": False,
            "format_name": "Standard",
            "issues": [
                {
                    "severity": "error",
                    "code": "DECK_TOO_SMALL",
                    "message": "Deck has 50 cards, minimum is 60",
                    "details": {"actual": 50, "required": 60},
                },
                {
                    "severity": "error",
                    "code": "TOO_MANY_COPIES",
                    "message": "'Lightning Bolt' has 8 copies, maximum is 4",
                    "details": {"card_name": "Lightning Bolt", "actual": 8, "maximum": 4},
                },
                {
                    "severity": "error",
                    "code": "BANNED_CARD",
                    "message": "'Splinter Twin' is banned in Standard",
                    "details": {"card_name": "Splinter Twin", "format": "Standard"},
                },
            ],
            "stats": {},
            "total_cards": 50,
            "unique_cards": 10,
            "commander": None,
        }

        with patch(
            "bff_service.services.library_client.LibraryServiceClient.validate_deck",
            new_callable=AsyncMock,
        ) as mock_validate:
            mock_validate.return_value = mock_response

            response = client.post(f"/api/v1/decks/{deck_id}/validate")

            assert response.status_code == 200
            data = response.json()
            assert data["is_valid"] is False
            assert len(data["issues"]) == 3

    def test_validate_deck_commander_issues(self, client):
        """Test deck validation for Commander-specific issues."""
        deck_id = uuid.uuid4()
        mock_response = {
            "is_valid": False,
            "format_name": "Commander",
            "issues": [
                {
                    "severity": "error",
                    "code": "INVALID_COMMANDER",
                    "message": "'Lightning Bolt' is not a Legendary creature",
                    "details": {"type_line": "Instant"},
                },
            ],
            "stats": {},
            "total_cards": 100,
            "unique_cards": 100,
            "commander": "Lightning Bolt",
        }

        with patch(
            "bff_service.services.library_client.LibraryServiceClient.validate_deck",
            new_callable=AsyncMock,
        ) as mock_validate:
            mock_validate.return_value = mock_response

            response = client.post(
                f"/api/v1/decks/{deck_id}/validate",
                params={"format_name": "commander"},
            )

            assert response.status_code == 200
            data = response.json()
            assert data["is_valid"] is False
            assert data["issues"][0]["code"] == "INVALID_COMMANDER"

    def test_analyze_deck_success(self, client):
        """Test successful deck analysis."""
        deck_id = uuid.uuid4()
        mock_response = {
            "deck_id": str(deck_id),
            "deck_name": "Red Deck Wins",
            "total_cards": 60,
            "unique_cards": 25,
            "mana_curve": [
                {"cmc": 0, "count": 0, "cards": []},
                {"cmc": 1, "count": 12, "cards": ["Lightning Bolt", "Goblin Guide"]},
                {"cmc": 2, "count": 8, "cards": ["Keldon Marauders"]},
                {"cmc": 3, "count": 6, "cards": []},
                {"cmc": 4, "count": 4, "cards": []},
                {"cmc": 5, "count": 2, "cards": []},
                {"cmc": 6, "count": 2, "cards": []},
                {"cmc": 7, "count": 0, "cards": []},
            ],
            "average_cmc": 1.85,
            "color_distribution": [
                {"color": "R", "count": 40, "percentage": 66.7, "symbols": "{R}"},
            ],
            "color_identity": ["R"],
            "type_distribution": [
                {"type_name": "Creature", "count": 20, "percentage": 33.3},
                {"type_name": "Instant", "count": 12, "percentage": 20.0},
                {"type_name": "Sorcery", "count": 8, "percentage": 13.3},
                {"type_name": "Land", "count": 20, "percentage": 33.3},
            ],
            "estimated_price_usd": None,
            "commander": None,
            "land_count": 20,
            "creature_count": 20,
            "spell_count": 20,
            "non_land_permanents": 20,
        }

        with patch(
            "bff_service.services.library_client.LibraryServiceClient.analyze_deck",
            new_callable=AsyncMock,
        ) as mock_analyze:
            mock_analyze.return_value = mock_response

            response = client.get(f"/api/v1/decks/{deck_id}/analyze")

            assert response.status_code == 200
            data = response.json()
            assert data["deck_name"] == "Red Deck Wins"
            assert data["total_cards"] == 60
            assert data["average_cmc"] == 1.85
            assert len(data["mana_curve"]) == 8

    def test_analyze_deck_commander(self, client):
        """Test deck analysis for Commander deck."""
        deck_id = uuid.uuid4()
        mock_response = {
            "deck_id": str(deck_id),
            "deck_name": "Elesh Norn Control",
            "total_cards": 100,
            "unique_cards": 100,
            "mana_curve": [
                {"cmc": 0, "count": 2, "cards": []},
                {"cmc": 1, "count": 5, "cards": []},
                {"cmc": 2, "count": 10, "cards": []},
                {"cmc": 3, "count": 15, "cards": []},
                {"cmc": 4, "count": 20, "cards": []},
                {"cmc": 5, "count": 15, "cards": []},
                {"cmc": 6, "count": 10, "cards": []},
                {"cmc": 7, "count": 8, "cards": []},
            ],
            "average_cmc": 3.92,
            "color_distribution": [
                {"color": "W", "count": 60, "percentage": 60.0, "symbols": "{W}"},
            ],
            "color_identity": ["W"],
            "type_distribution": [
                {"type_name": "Creature", "count": 25, "percentage": 25.0},
                {"type_name": "Instant", "count": 15, "percentage": 15.0},
                {"type_name": "Sorcery", "count": 10, "percentage": 10.0},
                {"type_name": "Artifact", "count": 10, "percentage": 10.0},
                {"type_name": "Enchantment", "count": 15, "percentage": 15.0},
                {"type_name": "Land", "count": 35, "percentage": 35.0},
            ],
            "estimated_price_usd": 250.50,
            "commander": "Elesh Norn, Grand Cenobite",
            "land_count": 35,
            "creature_count": 25,
            "spell_count": 25,
            "non_land_permanents": 50,
        }

        with patch(
            "bff_service.services.library_client.LibraryServiceClient.analyze_deck",
            new_callable=AsyncMock,
        ) as mock_analyze:
            mock_analyze.return_value = mock_response

            response = client.get(f"/api/v1/decks/{deck_id}/analyze")

            assert response.status_code == 200
            data = response.json()
            assert data["commander"] == "Elesh Norn, Grand Cenobite"
            assert data["unique_cards"] == 100  # Singleton

    def test_get_suggestions_success(self, client):
        """Test successful deck suggestions."""
        deck_id = uuid.uuid4()
        mock_response = {
            "deck_id": str(deck_id),
            "deck_name": "Red Deck Wins",
            "current_card_count": 60,
            "suggestions": [
                {
                    "card_name": "Lightning Bolt",
                    "catalog_item_id": str(uuid.uuid4()),
                    "reason": "Format staple for R deck",
                    "relevance_score": 0.8,
                    "category": "staple",
                    "type_line": "Instant",
                    "mana_cost": "{R}",
                    "image_uri": "https://example.com/bolt.jpg",
                },
                {
                    "card_name": "Goblin Guide",
                    "catalog_item_id": str(uuid.uuid4()),
                    "reason": "Format staple for R deck",
                    "relevance_score": 0.75,
                    "category": "staple",
                    "type_line": "Creature — Goblin Scout",
                    "mana_cost": "{R}",
                    "image_uri": "https://example.com/guide.jpg",
                },
            ],
            "mana_curve_suggestions": [],
            "color_balance_suggestions": [
                {
                    "card_name": "Lightning Bolt",
                    "catalog_item_id": str(uuid.uuid4()),
                    "reason": "Format staple for R deck",
                    "relevance_score": 0.8,
                    "category": "staple",
                    "type_line": "Instant",
                    "mana_cost": "{R}",
                    "image_uri": "https://example.com/bolt.jpg",
                },
            ],
            "archetype_suggestions": [],
        }

        with patch(
            "bff_service.services.library_client.LibraryServiceClient.get_deck_suggestions",
            new_callable=AsyncMock,
        ) as mock_suggestions:
            mock_suggestions.return_value = mock_response

            response = client.get(f"/api/v1/decks/{deck_id}/suggestions")

            assert response.status_code == 200
            data = response.json()
            assert data["deck_name"] == "Red Deck Wins"
            assert len(data["suggestions"]) == 2
            assert data["suggestions"][0]["card_name"] == "Lightning Bolt"

    def test_get_suggestions_with_limit(self, client):
        """Test deck suggestions with custom limit."""
        deck_id = uuid.uuid4()

        # Create 15 suggestions
        suggestions = [
            {
                "card_name": f"Card {i}",
                "catalog_item_id": str(uuid.uuid4()),
                "reason": f"Suggestion {i}",
                "relevance_score": 0.8 - (i * 0.01),
                "category": "staple",
                "type_line": "Instant",
                "mana_cost": "{R}",
                "image_uri": f"https://example.com/card{i}.jpg",
            }
            for i in range(15)
        ]

        mock_response = {
            "deck_id": str(deck_id),
            "deck_name": "Test Deck",
            "current_card_count": 60,
            "suggestions": suggestions[:5],  # Limited to 5
            "mana_curve_suggestions": [],
            "color_balance_suggestions": suggestions[:3],
            "archetype_suggestions": [],
        }

        with patch(
            "bff_service.services.library_client.LibraryServiceClient.get_deck_suggestions",
            new_callable=AsyncMock,
        ) as mock_suggestions:
            mock_suggestions.return_value = mock_response

            response = client.get(
                f"/api/v1/decks/{deck_id}/suggestions",
                params={"limit": 5},
            )

            assert response.status_code == 200
            data = response.json()
            assert len(data["suggestions"]) == 5

    def test_get_suggestions_with_categories(self, client):
        """Test deck suggestions have proper categories."""
        deck_id = uuid.uuid4()
        mock_response = {
            "deck_id": str(deck_id),
            "deck_name": "Test Deck",
            "current_card_count": 60,
            "suggestions": [
                {
                    "card_name": "Lightning Bolt",
                    "catalog_item_id": str(uuid.uuid4()),
                    "reason": "Format staple",
                    "relevance_score": 0.8,
                    "category": "staple",
                    "type_line": "Instant",
                    "mana_cost": "{R}",
                    "image_uri": "https://example.com/bolt.jpg",
                },
                {
                    "card_name": "Wasteland",
                    "catalog_item_id": str(uuid.uuid4()),
                    "reason": "Utility land for disruption",
                    "relevance_score": 0.6,
                    "category": "utility",
                    "type_line": "Land",
                    "mana_cost": "",
                    "image_uri": "https://example.com/wasteland.jpg",
                },
                {
                    "card_name": "Monastery Swiftspear",
                    "catalog_item_id": str(uuid.uuid4()),
                    "reason": "Low-cost creature for early board presence",
                    "relevance_score": 0.5,
                    "category": "creature_fill",
                    "type_line": "Creature — Human Monk",
                    "mana_cost": "{R}",
                    "image_uri": "https://example.com/swiftspear.jpg",
                },
            ],
            "mana_curve_suggestions": [
                {
                    "card_name": "Monastery Swiftspear",
                    "catalog_item_id": str(uuid.uuid4()),
                    "reason": "Low-cost creature",
                    "relevance_score": 0.5,
                    "category": "creature_fill",
                    "type_line": "Creature — Human Monk",
                    "mana_cost": "{R}",
                    "image_uri": "https://example.com/swiftspear.jpg",
                },
            ],
            "color_balance_suggestions": [
                {
                    "card_name": "Lightning Bolt",
                    "catalog_item_id": str(uuid.uuid4()),
                    "reason": "Format staple",
                    "relevance_score": 0.8,
                    "category": "staple",
                    "type_line": "Instant",
                    "mana_cost": "{R}",
                    "image_uri": "https://example.com/bolt.jpg",
                },
            ],
            "archetype_suggestions": [
                {
                    "card_name": "Wasteland",
                    "catalog_item_id": str(uuid.uuid4()),
                    "reason": "Utility land",
                    "relevance_score": 0.6,
                    "category": "utility",
                    "type_line": "Land",
                    "mana_cost": "",
                    "image_uri": "https://example.com/wasteland.jpg",
                },
            ],
        }

        with patch(
            "bff_service.services.library_client.LibraryServiceClient.get_deck_suggestions",
            new_callable=AsyncMock,
        ) as mock_suggestions:
            mock_suggestions.return_value = mock_response

            response = client.get(f"/api/v1/decks/{deck_id}/suggestions")

            assert response.status_code == 200
            data = response.json()

            # Check that categories are present
            categories = {s["category"] for s in data["suggestions"]}
            assert "staple" in categories
            assert "utility" in categories
            assert "creature_fill" in categories

            # Check categorized lists
            assert len(data["color_balance_suggestions"]) == 1
            assert len(data["archetype_suggestions"]) == 1
            assert len(data["mana_curve_suggestions"]) == 1

    def test_get_suggestions_empty(self, client):
        """Test deck suggestions when deck is complete."""
        deck_id = uuid.uuid4()
        mock_response = {
            "deck_id": str(deck_id),
            "deck_name": "Complete Deck",
            "current_card_count": 60,
            "suggestions": [],
            "mana_curve_suggestions": [],
            "color_balance_suggestions": [],
            "archetype_suggestions": [],
        }

        with patch(
            "bff_service.services.library_client.LibraryServiceClient.get_deck_suggestions",
            new_callable=AsyncMock,
        ) as mock_suggestions:
            mock_suggestions.return_value = mock_response

            response = client.get(f"/api/v1/decks/{deck_id}/suggestions")

            assert response.status_code == 200
            data = response.json()
            assert data["suggestions"] == []
            assert data["deck_name"] == "Complete Deck"

    # ========================================================================
    # Error Handling Tests
    # ========================================================================

    def test_validate_deck_not_found(self, client):
        """Test deck validation when deck doesn't exist."""
        from bff_service.services.base_client import NotFoundError

        deck_id = uuid.uuid4()

        with patch(
            "bff_service.services.library_client.LibraryServiceClient.validate_deck",
            new_callable=AsyncMock,
        ) as mock_validate:
            mock_validate.side_effect = NotFoundError(
                "Deck not found", "library", 404
            )

            response = client.post(f"/api/v1/decks/{deck_id}/validate")

            assert response.status_code == 404
            data = response.json()
            assert data["code"] == "DECK_NOT_FOUND"

    def test_validate_deck_service_error(self, client):
        """Test deck validation when library service is unavailable."""
        from bff_service.services.base_client import InternalServiceError

        deck_id = uuid.uuid4()

        with patch(
            "bff_service.services.library_client.LibraryServiceClient.validate_deck",
            new_callable=AsyncMock,
        ) as mock_validate:
            mock_validate.side_effect = InternalServiceError(
                "Internal server error", "library", 500
            )

            response = client.post(f"/api/v1/decks/{deck_id}/validate")

            assert response.status_code == 502
            data = response.json()
            assert data["code"] == "SERVICE_ERROR"

    def test_analyze_deck_not_found(self, client):
        """Test deck analysis when deck doesn't exist."""
        from bff_service.services.base_client import NotFoundError

        deck_id = uuid.uuid4()

        with patch(
            "bff_service.services.library_client.LibraryServiceClient.analyze_deck",
            new_callable=AsyncMock,
        ) as mock_analyze:
            mock_analyze.side_effect = NotFoundError(
                "Deck not found", "library", 404
            )

            response = client.get(f"/api/v1/decks/{deck_id}/analyze")

            assert response.status_code == 404
            data = response.json()
            assert data["code"] == "DECK_NOT_FOUND"

    def test_analyze_deck_service_error(self, client):
        """Test deck analysis when library service is unavailable."""
        from bff_service.services.base_client import InternalServiceError

        deck_id = uuid.uuid4()

        with patch(
            "bff_service.services.library_client.LibraryServiceClient.analyze_deck",
            new_callable=AsyncMock,
        ) as mock_analyze:
            mock_analyze.side_effect = InternalServiceError(
                "Internal server error", "library", 500
            )

            response = client.get(f"/api/v1/decks/{deck_id}/analyze")

            assert response.status_code == 502
            data = response.json()
            assert data["code"] == "SERVICE_ERROR"

    def test_suggestions_deck_not_found(self, client):
        """Test deck suggestions when deck doesn't exist."""
        from bff_service.services.base_client import NotFoundError

        deck_id = uuid.uuid4()

        with patch(
            "bff_service.services.library_client.LibraryServiceClient.get_deck_suggestions",
            new_callable=AsyncMock,
        ) as mock_suggestions:
            mock_suggestions.side_effect = NotFoundError(
                "Deck not found", "library", 404
            )

            response = client.get(f"/api/v1/decks/{deck_id}/suggestions")

            assert response.status_code == 404
            data = response.json()
            assert data["code"] == "DECK_NOT_FOUND"

    def test_suggestions_service_error(self, client):
        """Test deck suggestions when library service is unavailable."""
        from bff_service.services.base_client import InternalServiceError

        deck_id = uuid.uuid4()

        with patch(
            "bff_service.services.library_client.LibraryServiceClient.get_deck_suggestions",
            new_callable=AsyncMock,
        ) as mock_suggestions:
            mock_suggestions.side_effect = InternalServiceError(
                "Internal server error", "library", 500
            )

            response = client.get(f"/api/v1/decks/{deck_id}/suggestions")

            assert response.status_code == 502
            data = response.json()
            assert data["code"] == "SERVICE_ERROR"


class TestDeckCardRoutes:
    """Tests para endpoints CRUD de DeckCard (lista abstracta del mazo)."""

    def _make_card_response(self, deck_id: uuid.UUID, catalog_item_id: uuid.UUID) -> dict:
        return {
            "id": str(uuid.uuid4()),
            "deck_id": str(deck_id),
            "catalog_item_id": str(catalog_item_id),
            "preferred_print_id": None,
            "quantity": 4,
            "is_sideboard": False,
            "owned_count": 2,
            "proxy_count": 2,
            "catalog_name": "Lightning Bolt",
            "preferred_print_name": None,
            "created_at": "2024-01-01T00:00:00Z",
            "updated_at": "2024-01-01T00:00:00Z",
        }

    def test_add_deck_card_success(self, client):
        """Agregar carta al mazo retorna 201 con datos de la carta."""
        deck_id = uuid.uuid4()
        catalog_item_id = uuid.uuid4()
        mock_response = self._make_card_response(deck_id, catalog_item_id)

        with patch(
            "bff_service.services.library_client.LibraryServiceClient.add_deck_card",
            new_callable=AsyncMock,
        ) as mock_add:
            mock_add.return_value = mock_response

            response = client.post(
                f"/api/v1/decks/{deck_id}/cards",
                json={
                    "catalog_item_id": str(catalog_item_id),
                    "quantity": 4,
                    "is_sideboard": False,
                },
            )

            assert response.status_code == 201
            data = response.json()
            assert data["catalog_item_id"] == str(catalog_item_id)
            assert data["quantity"] == 4
            mock_add.assert_called_once()

    def test_add_deck_card_validation_error(self, client):
        """Cantidad 0 falla validación antes de llegar al servicio."""
        deck_id = uuid.uuid4()
        response = client.post(
            f"/api/v1/decks/{deck_id}/cards",
            json={
                "catalog_item_id": str(uuid.uuid4()),
                "quantity": 0,  # inválido: mínimo 1
            },
        )
        assert response.status_code == 422

    def test_list_deck_cards_success(self, client):
        """Listar cartas del mazo retorna lista con owned_count y proxy_count."""
        deck_id = uuid.uuid4()
        catalog_item_id = uuid.uuid4()
        mock_response = {
            "items": [self._make_card_response(deck_id, catalog_item_id)],
            "total": 1,
            "page": 1,
            "limit": 100,
        }

        with patch(
            "bff_service.services.library_client.LibraryServiceClient.get_deck_cards",
            new_callable=AsyncMock,
        ) as mock_list:
            mock_list.return_value = mock_response

            response = client.get(f"/api/v1/decks/{deck_id}/cards")

            assert response.status_code == 200
            data = response.json()
            assert data["total"] == 1
            assert len(data["items"]) == 1
            assert data["items"][0]["proxy_count"] == 2

    def test_list_deck_cards_only_proxies_filter(self, client):
        """El filtro only_proxies se pasa al cliente."""
        deck_id = uuid.uuid4()
        mock_response = {"items": [], "total": 0, "page": 1, "limit": 100}

        with patch(
            "bff_service.services.library_client.LibraryServiceClient.get_deck_cards",
            new_callable=AsyncMock,
        ) as mock_list:
            mock_list.return_value = mock_response

            response = client.get(
                f"/api/v1/decks/{deck_id}/cards",
                params={"only_proxies": "true"},
            )

            assert response.status_code == 200
            mock_list.assert_called_once()
            call_kwargs = mock_list.call_args.kwargs
            assert call_kwargs["only_proxies"] is True

    def test_update_deck_card_success(self, client):
        """Actualizar cantidad de una carta en el mazo."""
        deck_id = uuid.uuid4()
        card_id = uuid.uuid4()
        catalog_item_id = uuid.uuid4()
        mock_response = self._make_card_response(deck_id, catalog_item_id)
        mock_response["quantity"] = 2

        with patch(
            "bff_service.services.library_client.LibraryServiceClient.update_deck_card",
            new_callable=AsyncMock,
        ) as mock_update:
            mock_update.return_value = mock_response

            response = client.patch(
                f"/api/v1/decks/{deck_id}/cards/{card_id}",
                json={"quantity": 2},
            )

            assert response.status_code == 200
            data = response.json()
            assert data["quantity"] == 2
            mock_update.assert_called_once()

    def test_delete_deck_card_success(self, client):
        """Eliminar carta del mazo retorna 204."""
        deck_id = uuid.uuid4()
        card_id = uuid.uuid4()

        with patch(
            "bff_service.services.library_client.LibraryServiceClient.delete_deck_card",
            new_callable=AsyncMock,
        ) as mock_delete:
            mock_delete.return_value = None

            response = client.delete(f"/api/v1/decks/{deck_id}/cards/{card_id}")

            assert response.status_code == 204
            mock_delete.assert_called_once()

    def test_add_deck_card_unauthorized(self, test_app):
        """Sin auth retorna 401."""
        deck_id = uuid.uuid4()
        with TestClient(test_app) as unauth_client:
            response = unauth_client.post(
                f"/api/v1/decks/{deck_id}/cards",
                json={"catalog_item_id": str(uuid.uuid4()), "quantity": 1},
            )
            assert response.status_code == 401


class TestProxyPdfRoute:
    """Tests del endpoint GET /decks/{id}/proxy-pdf."""

    def test_genera_pdf_exitoso(self, client):
        """Con cartas válidas retorna application/pdf."""
        deck_id = uuid.uuid4()
        mock_cards = {
            "items": [
                {
                    "id": str(uuid.uuid4()),
                    "deck_id": str(deck_id),
                    "catalog_item_id": str(uuid.uuid4()),
                    "card_name": "Lightning Bolt",
                    "quantity": 4,
                    "is_sideboard": False,
                    "image_uri": None,
                    "proxy_image_uri": None,
                    "owned_count": 2,
                    "proxy_count": 2,
                    "created_at": "2026-01-01T00:00:00",
                    "updated_at": "2026-01-01T00:00:00",
                }
            ],
            "total": 1,
            "total_quantity": 4,
            "total_owned": 2,
            "total_proxies": 2,
        }

        with patch(
            "bff_service.services.library_client.LibraryServiceClient.get_deck_cards",
            new_callable=AsyncMock,
        ) as mock_cards_call:
            mock_cards_call.return_value = mock_cards

            response = client.get(f"/api/v1/decks/{deck_id}/proxy-pdf")

        assert response.status_code == 200
        assert response.headers["content-type"] == "application/pdf"
        assert response.content[:4] == b"%PDF"
        assert f"proxy-deck-{deck_id}" in response.headers["content-disposition"]

    def test_mazo_vacio_genera_pdf(self, client):
        """Mazo sin cartas genera PDF vacío pero válido."""
        deck_id = uuid.uuid4()
        mock_cards = {
            "items": [],
            "total": 0,
            "total_quantity": 0,
            "total_owned": 0,
            "total_proxies": 0,
        }

        with patch(
            "bff_service.services.library_client.LibraryServiceClient.get_deck_cards",
            new_callable=AsyncMock,
        ) as mock_cards_call:
            mock_cards_call.return_value = mock_cards

            response = client.get(f"/api/v1/decks/{deck_id}/proxy-pdf")

        assert response.status_code == 200
        assert response.content[:4] == b"%PDF"

    def test_mazo_no_encontrado_retorna_404(self, client):
        """Si el mazo no existe retorna 404."""
        from bff_service.services.base_client import NotFoundError

        deck_id = uuid.uuid4()

        with patch(
            "bff_service.services.library_client.LibraryServiceClient.get_deck_cards",
            new_callable=AsyncMock,
            side_effect=NotFoundError(message="Deck not found", service="library"),
        ):
            response = client.get(f"/api/v1/decks/{deck_id}/proxy-pdf")

        assert response.status_code == 404

    def test_sin_auth_retorna_401(self, test_app):
        """Sin autenticación retorna 401."""
        deck_id = uuid.uuid4()
        with TestClient(test_app) as unauth_client:
            response = unauth_client.get(f"/api/v1/decks/{deck_id}/proxy-pdf")
        assert response.status_code == 401

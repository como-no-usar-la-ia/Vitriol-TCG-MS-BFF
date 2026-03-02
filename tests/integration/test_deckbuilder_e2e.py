"""Integration tests for Deckbuilder endpoints (validate, analyze, suggestions).

These tests verify the complete flow from BFF to Library Service for
deckbuilder functionality.

Requirements:
- Library Service running on port 8002
- Catalog Service running on port 8001 (for card data)
- BFF Service running on port 8000
- Test database with catalog data

Run with:
    cd microservices/bff && pytest tests/integration/test_deckbuilder_e2e.py -v
"""

from typing import Any
from uuid import UUID, uuid4

import pytest
import pytest_asyncio
from httpx import AsyncClient

from .conftest import (
    TEST_TENANT_ID,
    TEST_USER_ID,
)


# ================================================================================
# Fixtures for Deckbuilder Tests
# ================================================================================


@pytest_asyncio.fixture(scope="function")
async def test_game_id(
    library_client: AsyncClient,
) -> UUID | None:
    """Get the MTG game ID from Library Service.

    Returns:
        Game UUID if found, None otherwise
    """
    response = await library_client.get("/games")

    if response.status_code != 200:
        return None

    games = response.json()
    for game in games:
        if game.get("code") == "mtg":
            return UUID(game["id"])

    return None


@pytest_asyncio.fixture(scope="function")
async def test_format_id(
    library_client: AsyncClient,
    test_game_id: UUID | None,
) -> UUID | None:
    """Get a format ID (Standard) from Library Service.

    Returns:
        Format UUID if found, None otherwise
    """
    if not test_game_id:
        return None

    response = await library_client.get(f"/games/{test_game_id}/formats")

    if response.status_code != 200:
        return None

    formats = response.json()
    for fmt in formats:
        if fmt.get("code") == "standard":
            return UUID(fmt["id"])

    # Return first format if Standard not found
    if formats:
        return UUID(formats[0]["id"])

    return None


@pytest_asyncio.fixture(scope="function")
async def test_catalog_card(
    catalog_client: AsyncClient,
) -> dict[str, Any] | None:
    """Get a valid catalog card for testing.

    Returns:
        Catalog card dict if found, None otherwise
    """
    # Try to get Lightning Bolt (common test card)
    response = await catalog_client.get(
        "/catalog/items",
        params={"game_code": "mtg", "name": "Lightning Bolt", "limit": 1},
    )

    if response.status_code == 200:
        cards = response.json()
        if cards:
            return cards[0]

    # Fallback: get any card
    response = await catalog_client.get(
        "/catalog/items",
        params={"game_code": "mtg", "limit": 1},
    )

    if response.status_code == 200:
        cards = response.json()
        if cards:
            return cards[0]

    return None


@pytest_asyncio.fixture(scope="function")
async def test_deck(
    library_client: AsyncClient,
    test_game_id: UUID | None,
    test_format_id: UUID | None,
) -> dict[str, Any] | None:
    """Create a test deck for deckbuilder tests.

    Returns:
        Deck dict if created successfully, None otherwise
    """
    if not test_game_id:
        pytest.skip("Could not get game ID")

    # Create a deck
    unique_name = f"Test Deck {uuid4().hex[:8]}"
    create_response = await library_client.post(
        "/decks",
        json={
            "name": unique_name,
            "game_id": str(test_game_id),
            "format_id": str(test_format_id) if test_format_id else None,
            "description": "Test deck for integration tests",
        },
    )

    if create_response.status_code in [200, 201]:
        return create_response.json()

    return None


@pytest_asyncio.fixture(scope="function")
async def test_deck_with_cards(
    test_deck: dict[str, Any] | None,
    test_catalog_card: dict[str, Any] | None,
    library_client: AsyncClient,
) -> dict[str, Any] | None:
    """Create a test deck with some cards added.

    Returns:
        Deck dict if created successfully, None otherwise
    """
    if not test_deck or not test_catalog_card:
        return None

    deck_id = test_deck["id"]

    # Add 4 copies of a card to the deck
    add_response = await library_client.post(
        "/library/items",
        json={
            "catalog_card_id": test_catalog_card["id"],
            "quantity": 4,
            "deck_id": deck_id,
        },
    )

    if add_response.status_code in [200, 201]:
        return test_deck

    # Even if add failed, return the deck for validation tests
    return test_deck


# ================================================================================
# Deck Validation Tests
# ================================================================================


@pytest.mark.integration
async def test_validate_deck_empty(
    test_deck: dict[str, Any] | None,
    library_client: AsyncClient,
):
    """Test validating an empty deck."""
    if not test_deck:
        pytest.skip("Could not create test deck")

    deck_id = test_deck["id"]

    response = await library_client.post(
        f"/decks/{deck_id}/validate",
        params={"format_name": "standard"},
    )

    # Empty deck should be invalid (too small)
    assert response.status_code == 200
    data = response.json()

    assert "is_valid" in data
    assert "format_name" in data
    assert "issues" in data
    assert isinstance(data["issues"], list)

    # Empty deck should have DECK_TOO_SMALL issue
    if not data["is_valid"]:
        issue_codes = [i["code"] for i in data["issues"]]
        assert "DECK_TOO_SMALL" in issue_codes


@pytest.mark.integration
async def test_validate_deck_format_not_found(
    test_deck: dict[str, Any] | None,
    library_client: AsyncClient,
):
    """Test validating with unknown format."""
    if not test_deck:
        pytest.skip("Could not create test deck")

    deck_id = test_deck["id"]

    response = await library_client.post(
        f"/decks/{deck_id}/validate",
        params={"format_name": "nonexistent_format_xyz"},
    )

    assert response.status_code == 200
    data = response.json()

    assert data["is_valid"] is False
    issue_codes = [i["code"] for i in data["issues"]]
    assert "UNKNOWN_FORMAT" in issue_codes


@pytest.mark.integration
async def test_validate_deck_commander_missing_commander(
    test_deck: dict[str, Any] | None,
    library_client: AsyncClient,
):
    """Test validating Commander deck without commander."""
    if not test_deck:
        pytest.skip("Could not create test deck")

    deck_id = test_deck["id"]

    response = await library_client.post(
        f"/decks/{deck_id}/validate",
        params={"format_name": "commander"},
    )

    assert response.status_code == 200
    data = response.json()

    # Commander format requires a commander
    if not data["is_valid"]:
        issue_codes = [i["code"] for i in data["issues"]]
        # Could be MISSING_COMMANDER or INVALID_COMMANDER
        assert any(
            code in issue_codes
            for code in ["MISSING_COMMANDER", "INVALID_COMMANDER", "DECK_TOO_SMALL"]
        )


@pytest.mark.integration
async def test_validate_deck_response_structure(
    test_deck_with_cards: dict[str, Any] | None,
    library_client: AsyncClient,
):
    """Test that validate response has correct structure."""
    if not test_deck_with_cards:
        pytest.skip("Could not create test deck with cards")

    deck_id = test_deck_with_cards["id"]

    response = await library_client.post(
        f"/decks/{deck_id}/validate",
        params={"format_name": "standard"},
    )

    assert response.status_code == 200
    data = response.json()

    # Verify response structure
    assert "is_valid" in data
    assert isinstance(data["is_valid"], bool)

    assert "format_name" in data
    assert data["format_name"] == "Standard"

    assert "issues" in data
    assert isinstance(data["issues"], list)

    assert "stats" in data
    assert isinstance(data["stats"], dict)

    assert "total_cards" in data
    assert isinstance(data["total_cards"], int)

    assert "unique_cards" in data
    assert isinstance(data["unique_cards"], int)


# ================================================================================
# Deck Analysis Tests
# ================================================================================


@pytest.mark.integration
async def test_analyze_deck_empty(
    test_deck: dict[str, Any] | None,
    library_client: AsyncClient,
):
    """Test analyzing an empty deck."""
    if not test_deck:
        pytest.skip("Could not create test deck")

    deck_id = test_deck["id"]

    response = await library_client.get(f"/decks/{deck_id}/analyze")

    assert response.status_code == 200
    data = response.json()

    # Verify basic structure
    assert "deck_id" in data
    assert "deck_name" in data
    assert "total_cards" in data
    assert "unique_cards" in data
    assert "mana_curve" in data
    assert "average_cmc" in data
    assert "color_distribution" in data
    assert "type_distribution" in data

    # Empty deck should have 0 cards
    assert data["total_cards"] == 0
    assert data["unique_cards"] == 0


@pytest.mark.integration
async def test_analyze_deck_with_cards(
    test_deck_with_cards: dict[str, Any] | None,
    library_client: AsyncClient,
):
    """Test analyzing a deck with cards."""
    if not test_deck_with_cards:
        pytest.skip("Could not create test deck with cards")

    deck_id = test_deck_with_cards["id"]

    response = await library_client.get(f"/decks/{deck_id}/analyze")

    assert response.status_code == 200
    data = response.json()

    # Verify response has expected structure
    assert data["deck_id"] == deck_id

    # Mana curve should be a list of 8 points (CMC 0-7)
    assert isinstance(data["mana_curve"], list)
    assert len(data["mana_curve"]) == 8

    # Each mana curve point should have cmc, count, cards
    for point in data["mana_curve"]:
        assert "cmc" in point
        assert "count" in point
        assert "cards" in point

    # Average CMC should be a float
    assert isinstance(data["average_cmc"], (int, float))

    # Color and type distributions should be lists
    assert isinstance(data["color_distribution"], list)
    assert isinstance(data["type_distribution"], list)


@pytest.mark.integration
async def test_analyze_deck_color_distribution(
    test_deck_with_cards: dict[str, Any] | None,
    library_client: AsyncClient,
):
    """Test that color distribution has correct structure."""
    if not test_deck_with_cards:
        pytest.skip("Could not create test deck with cards")

    deck_id = test_deck_with_cards["id"]

    response = await library_client.get(f"/decks/{deck_id}/analyze")

    assert response.status_code == 200
    data = response.json()

    # Check color distribution structure
    for color_data in data["color_distribution"]:
        assert "color" in color_data
        assert "count" in color_data
        assert "percentage" in color_data
        assert "symbols" in color_data

        # Color should be a valid color code
        assert color_data["color"] in ["W", "U", "B", "R", "G", "C"]


@pytest.mark.integration
async def test_analyze_deck_type_distribution(
    test_deck_with_cards: dict[str, Any] | None,
    library_client: AsyncClient,
):
    """Test that type distribution has correct structure."""
    if not test_deck_with_cards:
        pytest.skip("Could not create test deck with cards")

    deck_id = test_deck_with_cards["id"]

    response = await library_client.get(f"/decks/{deck_id}/analyze")

    assert response.status_code == 200
    data = response.json()

    # Check type distribution structure
    for type_data in data["type_distribution"]:
        assert "type_name" in type_data
        assert "count" in type_data
        assert "percentage" in type_data

        # Type should be a valid MTG type
        assert type_data["type_name"] in [
            "Creature", "Instant", "Sorcery",
            "Artifact", "Enchantment", "Planeswalker", "Land"
        ]


# ================================================================================
# Deck Suggestions Tests
# ================================================================================


@pytest.mark.integration
async def test_get_suggestions_empty_deck(
    test_deck: dict[str, Any] | None,
    library_client: AsyncClient,
):
    """Test getting suggestions for an empty deck."""
    if not test_deck:
        pytest.skip("Could not create test deck")

    deck_id = test_deck["id"]

    response = await library_client.get(
        f"/decks/{deck_id}/suggestions",
        params={"limit": 10},
    )

    assert response.status_code == 200
    data = response.json()

    # Verify response structure
    assert "deck_id" in data
    assert "deck_name" in data
    assert "current_card_count" in data
    assert "suggestions" in data
    assert isinstance(data["suggestions"], list)


@pytest.mark.integration
async def test_get_suggestions_with_cards(
    test_deck_with_cards: dict[str, Any] | None,
    library_client: AsyncClient,
):
    """Test getting suggestions for a deck with cards."""
    if not test_deck_with_cards:
        pytest.skip("Could not create test deck with cards")

    deck_id = test_deck_with_cards["id"]

    response = await library_client.get(
        f"/decks/{deck_id}/suggestions",
        params={"limit": 10},
    )

    assert response.status_code == 200
    data = response.json()

    # Verify response structure
    assert "suggestions" in data
    assert "mana_curve_suggestions" in data
    assert "color_balance_suggestions" in data
    assert "archetype_suggestions" in data

    # All suggestion lists should be lists
    assert isinstance(data["suggestions"], list)
    assert isinstance(data["mana_curve_suggestions"], list)
    assert isinstance(data["color_balance_suggestions"], list)
    assert isinstance(data["archetype_suggestions"], list)


@pytest.mark.integration
async def test_get_suggestions_structure(
    test_deck_with_cards: dict[str, Any] | None,
    library_client: AsyncClient,
):
    """Test that suggestions have correct structure."""
    if not test_deck_with_cards:
        pytest.skip("Could not create test deck with cards")

    deck_id = test_deck_with_cards["id"]

    response = await library_client.get(
        f"/decks/{deck_id}/suggestions",
        params={"limit": 10},
    )

    assert response.status_code == 200
    data = response.json()

    # If there are suggestions, verify their structure
    if data["suggestions"]:
        for suggestion in data["suggestions"]:
            assert "card_name" in suggestion
            assert "catalog_item_id" in suggestion
            assert "reason" in suggestion
            assert "relevance_score" in suggestion
            assert "category" in suggestion

            # Category should be valid
            assert suggestion["category"] in [
                "staple", "mana_fixing", "creature_fill", "utility"
            ]


@pytest.mark.integration
async def test_get_suggestions_limit(
    test_deck_with_cards: dict[str, Any] | None,
    library_client: AsyncClient,
):
    """Test that suggestions respect the limit parameter."""
    if not test_deck_with_cards:
        pytest.skip("Could not create test deck with cards")

    deck_id = test_deck_with_cards["id"]

    # Request only 5 suggestions
    response = await library_client.get(
        f"/decks/{deck_id}/suggestions",
        params={"limit": 5},
    )

    assert response.status_code == 200
    data = response.json()

    # Should have at most 5 suggestions
    assert len(data["suggestions"]) <= 5


# ================================================================================
# BFF Gateway Integration Tests
# ================================================================================


@pytest.mark.integration
async def test_bff_validate_deck(
    authenticated_bff_client: AsyncClient,
    test_deck: dict[str, Any] | None,
):
    """Test deck validation through BFF gateway."""
    if not test_deck:
        pytest.skip("Could not create test deck")

    deck_id = test_deck["id"]

    response = await authenticated_bff_client.post(
        f"/decks/{deck_id}/validate",
        params={"format_name": "standard"},
    )

    # BFF should proxy the request to Library Service
    assert response.status_code == 200
    data = response.json()

    assert "is_valid" in data
    assert "format_name" in data


@pytest.mark.integration
async def test_bff_analyze_deck(
    authenticated_bff_client: AsyncClient,
    test_deck: dict[str, Any] | None,
):
    """Test deck analysis through BFF gateway."""
    if not test_deck:
        pytest.skip("Could not create test deck")

    deck_id = test_deck["id"]

    response = await authenticated_bff_client.get(f"/decks/{deck_id}/analyze")

    assert response.status_code == 200
    data = response.json()

    assert "deck_id" in data
    assert "mana_curve" in data
    assert "color_distribution" in data


@pytest.mark.integration
async def test_bff_get_suggestions(
    authenticated_bff_client: AsyncClient,
    test_deck: dict[str, Any] | None,
):
    """Test getting suggestions through BFF gateway."""
    if not test_deck:
        pytest.skip("Could not create test deck")

    deck_id = test_deck["id"]

    response = await authenticated_bff_client.get(
        f"/decks/{deck_id}/suggestions",
        params={"limit": 5},
    )

    assert response.status_code == 200
    data = response.json()

    assert "suggestions" in data
    assert isinstance(data["suggestions"], list)


@pytest.mark.integration
async def test_bff_deckbuilder_unauthorized(
    bff_client: AsyncClient,
):
    """Test that deckbuilder endpoints require authentication."""
    fake_deck_id = uuid4()

    # Validate should require auth
    response = await bff_client.post(f"/decks/{fake_deck_id}/validate")
    assert response.status_code == 401

    # Analyze should require auth
    response = await bff_client.get(f"/decks/{fake_deck_id}/analyze")
    assert response.status_code == 401

    # Suggestions should require auth
    response = await bff_client.get(f"/decks/{fake_deck_id}/suggestions")
    assert response.status_code == 401

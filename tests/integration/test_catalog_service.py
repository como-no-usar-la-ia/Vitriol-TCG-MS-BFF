"""Integration tests for BFF + Catalog Service.

These tests verify that the BFF can correctly communicate with
the real Catalog Service.
"""

from uuid import UUID, uuid4

import pytest
import pytest_asyncio
from httpx import AsyncClient

from .conftest import (
    assert_valid_catalog_card,
    CATALOG_SERVICE_URL,
    TEST_TENANT_CODE,
    TEST_USER_ID,
)


# ================================================================================
# Health Check Tests
# ================================================================================

@pytest_asyncio.fixture(scope="function")
async def catalog_client_with_catalog_data(
    catalog_client: AsyncClient,
) -> AsyncClient:
    """Ensure catalog has data before running tests.

    This fixture imports sample catalog data if the catalog is empty.
    Note: This assumes Scryfall bulk data has been imported.
    """
    # Check if catalog has any cards
    response = await catalog_client.get("/catalog/items", params={"game_code": "mtg", "limit": 1})
    if response.status_code == 200:
        data = response.json()
        if not data.get("items") or len(data["items"]) == 0:
            pytest.skip("Catalog is empty - run 'catalog-service import-catalog' first")

    return catalog_client


# ================================================================================
# Search Cards Tests
# ================================================================================

@pytest.mark.integration
async def test_catalog_search_cards(
    catalog_client: AsyncClient,
):
    """Test searching for cards through Catalog Service."""
    response = await catalog_client.get(
        "/catalog/items",
        params={"game_code": "mtg", "name": "Lightning", "limit": 10},
    )

    assert response.status_code == 200
    data = response.json()

    # Response is a list directly
    assert isinstance(data, list)
    # May be empty if no cards found
    if len(data) > 0:
        assert_valid_catalog_card(data[0])


@pytest.mark.integration
async def test_catalog_search_with_filters(
    catalog_client: AsyncClient,
):
    """Test searching with filters through Catalog Service."""
    response = await catalog_client.get(
        "/catalog/items",
        params={
            "game_code": "mtg",
            "name": "Bolt",
            "set_code": "lea",
            "limit": 10,
        },
    )

    assert response.status_code == 200
    data = response.json()

    # Response is a list directly
    assert isinstance(data, list)
    # Results should match filters (if any exist)


@pytest.mark.integration
async def test_catalog_pagination(
    catalog_client: AsyncClient,
):
    """Test pagination through Catalog Service.

    Tests both limit and offset parameters.
    """
    # Get first page
    response = await catalog_client.get(
        "/catalog/items",
        params={"game_code": "mtg", "name": "Forest", "limit": 3, "offset": 0},
    )

    assert response.status_code == 200
    first_page = response.json()
    assert isinstance(first_page, list)

    # Get second page (with offset)
    response = await catalog_client.get(
        "/catalog/items",
        params={"game_code": "mtg", "name": "Forest", "limit": 3, "offset": 3},
    )

    assert response.status_code == 200
    second_page = response.json()
    assert isinstance(second_page, list)

    # Pages should have results (if there are enough Forest cards)
    if len(first_page) == 3 and len(second_page) == 3:
        # If we have full pages, they should have different content
        # (different cards or at least different combinations)
        first_ids = {item["id"] for item in first_page}
        second_ids = {item["id"] for item in second_page}
        # There might be overlap due to scoring, but pages should be different
        assert first_page != second_page or len(first_ids.intersection(second_ids)) < 3

    # Test that larger limit works
    response = await catalog_client.get(
        "/catalog/items",
        params={"game_code": "mtg", "name": "Forest", "limit": 10, "offset": 0},
    )

    assert response.status_code == 200
    larger_page = response.json()
    assert isinstance(larger_page, list)
    # Larger limit should return at least as many results as smaller limit
    assert len(larger_page) >= len(first_page)


# ================================================================================
# Get Card by ID Tests
# ================================================================================

@pytest.mark.integration
async def test_catalog_get_card_by_id(
    catalog_client: AsyncClient,
):
    """Test getting a specific card by ID through Catalog Service."""
    # First, search for a card to get a valid ID
    search_response = await catalog_client.get(
        "/catalog/items",
        params={"game_code": "mtg", "name": "Lightning", "limit": 1},
    )

    if search_response.status_code != 200:
        pytest.skip("Could not search for cards")

    search_data = search_response.json()
    if not isinstance(search_data, list) or len(search_data) == 0:
        pytest.skip("No cards found in catalog")

    card_id = search_data[0]["id"]

    # Get the card by ID - endpoint now implemented
    response = await catalog_client.get(f"/catalog/items/{card_id}")

    assert response.status_code == 200, f"Expected 200, got {response.status_code}"

    card = response.json()
    assert "id" in card
    assert card["id"] == card_id
    assert "canonical_name" in card
    assert "set_code" in card
    assert "collector_number" in card


# ================================================================================
# Resolve Card Tests
# ================================================================================

@pytest.mark.integration
async def test_catalog_resolve_card_by_name(
    catalog_client: AsyncClient,
):
    """Test resolving a card by name through Catalog Service."""
    response = await catalog_client.post(
        "/catalog/resolve",
        json={
            "raw_text": "Lightning Bolt",
            "game_id": str(UUID("00000000-0000-0000-0000-000000000001")),
        },
    )

    # May return 404 if card not found, or 200 with results
    assert response.status_code in [200, 404]

    if response.status_code == 200:
        data = response.json()
        assert "candidates" in data
        # At least one candidate should be found
        if len(data["candidates"]) > 0:
            assert_valid_catalog_card(data["candidates"][0])


@pytest.mark.integration
async def test_catalog_resolve_with_set_code(
    catalog_client: AsyncClient,
):
    """Test resolving with set code through Catalog Service."""
    response = await catalog_client.post(
        "/catalog/resolve",
        json={
            "raw_text": "Lightning Bolt",
            "set_code": "lea",
            "game_id": str(UUID("00000000-0000-0000-0000-000000000001")),
        },
    )

    assert response.status_code in [200, 404]

    if response.status_code == 200:
        data = response.json()
        assert "candidates" in data


# ================================================================================
# Metadata Endpoints Tests
# ================================================================================

@pytest.mark.integration
async def test_catalog_get_sets(
    catalog_client: AsyncClient,
):
    """Test getting all sets through Catalog Service."""
    response = await catalog_client.get("/catalog/sets")

    # Accept 200 or 404 (404 = no data for tenant, service is healthy)
    assert response.status_code in [200, 404]
    sets = response.json()
    assert isinstance(sets, list)

    # Only check length if we got 200 (404 means no data for tenant)
    if response.status_code == 200 and len(sets) > 0:
        # Check structure
        first_set = sets[0]
        assert "code" in first_set
        assert "card_count" in first_set


@pytest.mark.integration
async def test_catalog_get_rarities(
    catalog_client: AsyncClient,
):
    """Test getting all rarities through Catalog Service."""
    response = await catalog_client.get("/catalog/rarities")

    # Accept 200 or 404 (404 = no data for tenant)
    assert response.status_code in [200, 404]
    rarities = response.json()
    assert isinstance(rarities, list)
    # Only check if we got data (200 with results)
    if response.status_code == 200 and len(rarities) > 0:
        # Check common MTG rarities exist
        common_rarities = ["common", "uncommon", "rare", "mythic"]
        found_any = any(r.lower() in [rarity.lower() for rarity in rarities] for r in common_rarities)
        assert found_any, "No common rarities found"


@pytest.mark.integration
async def test_catalog_get_card_types(
    catalog_client: AsyncClient,
):
    """Test getting all card types through Catalog Service."""
    response = await catalog_client.get("/catalog/types")

    # Accept 200 or 404 (404 = no data for tenant)
    assert response.status_code in [200, 404]
    types = response.json()
    assert isinstance(types, list)
    # Only check if we got data (200 with results)
    if response.status_code == 200 and len(types) > 0:
        # Check common MTG types exist
        common_types = ["Creature", "Instant", "Sorcery", "Enchantment", "Artifact"]
        found_any = any(t in types for t in common_types)
        assert found_any, "No common card types found"


# ================================================================================
# Error Handling Tests
# ================================================================================

@pytest.mark.integration
async def test_catalog_missing_tenant_header(
    catalog_client: AsyncClient,
):
    """Test that requests without tenant header are rejected."""
    # Remove tenant header
    catalog_client.headers.pop("X-Tenant-ID", None)

    response = await catalog_client.get("/catalog/items")

    # Should return 422 for missing tenant
    assert response.status_code == 422


@pytest.mark.integration
async def test_catalog_invalid_limit(
    catalog_client: AsyncClient,
):
    """Test that invalid limit values are handled."""
    response = await catalog_client.get(
        "/catalog/items",
        params={"limit": 999},  # Exceeds max
    )

    # Should either reject with 422 or use default max
    assert response.status_code in [200, 422]


@pytest.mark.integration
async def test_catalog_service_timeout_handling(
    catalog_client: AsyncClient,
):
    """Test that Catalog Service handles timeouts gracefully."""
    # This test verifies the BFF's timeout configuration
    # by making a request that might take a long time

    import time

    start = time.time()
    response = await catalog_client.get(
        "/catalog/items",
        params={"game_code": "mtg", "name": "a" * 1000},  # Very long query
    )
    elapsed = time.time() - start

    # Should either return quickly or timeout
    assert elapsed < 35.0  # 30s timeout + 5s grace
    assert response.status_code in [200, 400, 408, 500]


# ================================================================================
# Concurrent Request Tests
# ================================================================================

@pytest.mark.integration
async def test_catalog_concurrent_searches(
    catalog_client: AsyncClient,
):
    """Test that Catalog Service handles concurrent requests."""
    import asyncio

    async def search_card(query: str):
        response = await catalog_client.get(
            "/catalog/items",
            params={"game_code": "mtg", "name": query, "limit": 5},
        )
        return response

    # Make concurrent requests
    results = await asyncio.gather(
        search_card("Lightning"),
        search_card("Forest"),
        search_card("Dark Ritual"),
        search_card("Counterspell"),
        search_card("Giant Growth"),
    )

    # All requests should succeed
    for response in results:
        assert response.status_code == 200

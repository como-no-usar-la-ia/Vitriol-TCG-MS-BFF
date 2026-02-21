"""Integration tests for BFF + Search Service.

These tests verify that the BFF can correctly communicate with
the real Search Service.
"""

from uuid import UUID

import pytest
import pytest_asyncio
from httpx import AsyncClient


# ================================================================================
# Search Tests
# ================================================================================

@pytest.mark.integration
async def test_search_query(
    search_client: AsyncClient,
):
    """Test basic search query through Search Service."""
    response = await search_client.post(
        "/search",
        json={
            "query": "Lightning",
            "limit": 10,
        },
    )

    assert response.status_code == 200
    data = response.json()

    # API returns 'items' not 'results'
    assert "items" in data
    assert isinstance(data["items"], list)
    assert "total" in data


@pytest.mark.integration
async def test_search_with_filters(
    search_client: AsyncClient,
):
    """Test search with multiple filters through Search Service."""
    response = await search_client.post(
        "/search",
        json={
            "query": "Bolt",
            "set_code": "lea",
            "colors": ["R"],
            "rarity": "common",
            "min_cmc": 0.0,
            "max_cmc": 2.0,
            "limit": 10,
        },
    )

    assert response.status_code == 200
    data = response.json()

    assert "items" in data
    assert isinstance(data["items"], list)


@pytest.mark.integration
async def test_search_by_color(
    search_client: AsyncClient,
):
    """Test searching by color through Search Service."""
    response = await search_client.post(
        "/search",
        json={
            "query": "a",  # Minimal query to satisfy min_length=1
            "colors": ["R", "G"],  # Red and Green
            "limit": 10,
        },
    )

    assert response.status_code == 200
    data = response.json()

    assert "items" in data


@pytest.mark.integration
async def test_search_by_type(
    search_client: AsyncClient,
):
    """Test searching by card type through Search Service."""
    response = await search_client.post(
        "/search",
        json={
            "query": "a",  # Minimal query to satisfy min_length=1
            "card_type": "Instant",
            "limit": 10,
        },
    )

    assert response.status_code == 200
    data = response.json()

    assert "items" in data


@pytest.mark.integration
async def test_search_by_cmc_range(
    search_client: AsyncClient,
):
    """Test searching by CMC range through Search Service."""
    response = await search_client.post(
        "/search",
        json={
            "query": "a",  # Minimal query to satisfy min_length=1
            "min_cmc": 1.0,
            "max_cmc": 3.0,
            "limit": 10,
        },
    )

    assert response.status_code == 200
    data = response.json()

    assert "items" in data


@pytest.mark.integration
async def test_search_by_cmc_and_type(
    search_client: AsyncClient,
):
    """Test searching by CMC range and card type through Search Service."""
    response = await search_client.post(
        "/search",
        json={
            "query": "a",  # Minimal query to satisfy min_length=1
            "min_cmc": 1.0,
            "max_cmc": 3.0,
            "card_type": "Creature",
            "limit": 10,
        },
    )

    assert response.status_code == 200
    data = response.json()

    assert "items" in data


# ================================================================================
# Autocomplete Tests
# ================================================================================

@pytest.mark.integration
async def test_search_autocomplete(
    search_client: AsyncClient,
):
    """Test autocomplete suggestions through Search Service."""
    response = await search_client.post(
        "/search/suggest",
        json={
            "query": "Lig",
            "limit": 5,
        },
    )

    assert response.status_code == 200
    data = response.json()

    assert "items" in data
    assert isinstance(data["items"], list)


@pytest.mark.integration
async def test_search_autocomplete_empty_query(
    search_client: AsyncClient,
):
    """Test autocomplete with empty query (should fail validation)."""
    response = await search_client.post(
        "/search/suggest",
        json={
            "query": "",
            "limit": 5,
        },
    )

    # Empty query should fail validation (min_length=1)
    assert response.status_code == 422


# ================================================================================
# Get Item by ID Tests
# ================================================================================

@pytest.mark.integration
async def test_search_get_item_by_id(
    search_client: AsyncClient,
):
    """Test getting a specific item by ID through Search Service."""
    # First, search to get a valid ID
    search_response = await search_client.post(
        "/search",
        json={"query": "Lightning", "limit": 1},
    )

    if search_response.status_code != 200:
        pytest.skip("Could not perform search")

    search_data = search_response.json()
    if not search_data.get("items"):
        pytest.skip("No search results found")

    item_id = search_data["items"][0]["id"]

    # Get the item by ID
    response = await search_client.get(f"/search/item/{item_id}")

    assert response.status_code == 200
    item = response.json()

    assert item["id"] == item_id


@pytest.mark.integration
async def test_search_get_nonexistent_item(
    search_client: AsyncClient,
):
    """Test getting a non-existent item returns 404."""
    from uuid import uuid4

    fake_id = str(uuid4())
    response = await search_client.get(f"/search/item/{fake_id}")

    assert response.status_code == 404


# ================================================================================
# Metadata Endpoints Tests
# ================================================================================

@pytest.mark.integration
async def test_search_get_sets(
    search_client: AsyncClient,
):
    """Test getting all sets through Search Service."""
    response = await search_client.get("/search/sets")

    assert response.status_code == 200
    data = response.json()

    assert "sets" in data
    assert isinstance(data["sets"], list)
    assert len(data["sets"]) > 0


@pytest.mark.integration
async def test_search_get_rarities(
    search_client: AsyncClient,
):
    """Test getting all rarities through Search Service."""
    response = await search_client.get("/search/rarities")

    assert response.status_code == 200
    data = response.json()

    assert "rarities" in data
    assert isinstance(data["rarities"], list)
    assert "common" in data["rarities"]


@pytest.mark.integration
async def test_search_get_types(
    search_client: AsyncClient,
):
    """Test getting all card types through Search Service."""
    response = await search_client.get("/search/types")

    assert response.status_code == 200
    data = response.json()

    assert "types" in data
    assert isinstance(data["types"], list)


# ================================================================================
# Pagination Tests
# ================================================================================

@pytest.mark.integration
async def test_search_pagination(
    search_client: AsyncClient,
):
    """Test pagination of search results."""
    # Get first page
    response = await search_client.post(
        "/search",
        json={
            "query": "Forest",
            "page": 1,
            "limit": 5,
        },
    )

    assert response.status_code == 200
    first_page = response.json()

    # Get second page
    response = await search_client.post(
        "/search",
        json={
            "query": "Forest",
            "page": 2,
            "limit": 5,
        },
    )

    assert response.status_code == 200
    second_page = response.json()

    # If there are enough results, pages should be different
    if len(first_page["items"]) >= 5 and len(second_page["items"]) >= 5:
        assert first_page["items"][0]["id"] != second_page["items"][0]["id"]


# ================================================================================
# Error Handling Tests
# ================================================================================

@pytest.mark.integration
async def test_search_missing_tenant_header(
    search_client: AsyncClient,
):
    """Test that requests without tenant header use default tenant (200 OK).

    The Search Service has a fallback to default_tenant_id when X-Tenant-ID
    is not provided. This is intentional for Stage 1 MVP.
    """
    search_client.headers.pop("X-Tenant-ID", None)

    response = await search_client.post(
        "/search",
        json={"query": "Lightning"},
    )

    # Search service uses default tenant when header is missing (Stage 1 MVP behavior)
    assert response.status_code == 200


@pytest.mark.integration
async def test_search_invalid_limit(
    search_client: AsyncClient,
):
    """Test that invalid limit values are handled."""
    response = await search_client.post(
        "/search",
        json={
            "query": "Forest",
            "limit": 999,  # Exceeds max
        },
    )

    assert response.status_code in [200, 422]


@pytest.mark.integration
async def test_search_invalid_color(
    search_client: AsyncClient,
):
    """Test that invalid color values are rejected."""
    response = await search_client.post(
        "/search",
        json={
            "colors": ["INVALID_COLOR"],
        },
    )

    assert response.status_code == 422


# ================================================================================
# Health Check Tests
# ================================================================================

@pytest.mark.integration
async def test_search_health_endpoint(
    search_client: AsyncClient,
):
    """Test Search Service health endpoint."""
    response = await search_client.get("/health")

    assert response.status_code == 200
    data = response.json()

    assert "service" in data
    assert data["service"] == "search-service"
    assert "status" in data


# ================================================================================
# Complex Query Tests
# ================================================================================

@pytest.mark.integration
async def test_search_multiple_filters(
    search_client: AsyncClient,
):
    """Test search with multiple complex filters."""
    response = await search_client.post(
        "/search",
        json={
            "query": "Creature",
            "colors": ["G"],
            "card_type": "Creature",
            "rarity": "rare",
            "min_cmc": 2.0,
            "max_cmc": 5.0,
            "limit": 10,
        },
    )

    assert response.status_code == 200
    data = response.json()

    assert "items" in data


@pytest.mark.integration
async def test_search_color_include_mode(
    search_client: AsyncClient,
):
    """Test searching with color 'include' mode."""
    response = await search_client.post(
        "/search",
        json={
            "query": "a",  # Minimal query to satisfy min_length=1
            "colors": ["R", "G", "B"],
            "color_mode": "include",  # Must include at least one
            "limit": 10,
        },
    )

    assert response.status_code == 200
    data = response.json()

    assert "items" in data


@pytest.mark.integration
async def test_search_color_exact_mode(
    search_client: AsyncClient,
):
    """Test searching with color 'exact' mode."""
    response = await search_client.post(
        "/search",
        json={
            "query": "a",  # Minimal query to satisfy min_length=1
            "colors": ["R"],
            "color_mode": "exact",  # Must be exactly Red only
            "limit": 10,
        },
    )

    assert response.status_code == 200
    data = response.json()

    assert "items" in data

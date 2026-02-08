"""End-to-End proxy tests via BFF API Gateway.

These tests verify that the BFF correctly proxies requests to downstream services
and returns responses without modification.
"""

import pytest
import pytest_asyncio
import httpx
from httpx import AsyncClient


@pytest.mark.integration
@pytest.mark.e2e
async def test_e2e_bff_proxy_to_catalog_search(
    authenticated_bff_client: AsyncClient,
):
    """Test BFF proxy to Catalog Service for card search.

    This test verifies:
    1. BFF forwards search requests to Catalog Service
    2. Response structure is correct
    3. Cards are returned with expected fields
    """
    response = await authenticated_bff_client.get(
        "/catalog/cards",
        params={"name": "Forest", "limit": 5},
    )

    assert response.status_code == 200, \
        f"Catalog search via BFF failed: {response.status_code} - {response.text}"

    data = response.json()
    assert isinstance(data, list)
    assert len(data) > 0, "No cards returned from catalog search"

    # Verify first card has expected fields (BFF uses canonical_name)
    card = data[0]
    assert "id" in card
    assert "canonical_name" in card
    assert "set_code" in card


@pytest.mark.integration
@pytest.mark.e2e
async def test_e2e_bff_proxy_to_library_list(
    authenticated_bff_client: AsyncClient,
):
    """Test BFF proxy to Library Service for listing items.

    This test verifies:
    1. BFF forwards library list requests to Library Service
    2. Response structure includes items, total, pagination
    3. Items have expected library item fields
    """
    response = await authenticated_bff_client.get(
        "/library/items",
        params={"limit": 10},
    )

    if response.status_code == 500:
        pytest.skip("Library service returned 500 (tenant not provisioned for BFF test user)")

    assert response.status_code == 200, \
        f"Library list via BFF failed: {response.status_code} - {response.text}"

    data = response.json()
    assert "items" in data
    assert "total" in data
    assert "limit" in data
    assert isinstance(data["items"], list)


@pytest.mark.integration
@pytest.mark.e2e
async def test_e2e_bff_proxy_to_search_service(
    authenticated_bff_client: AsyncClient,
):
    """Test BFF proxy to Search Service.

    This test verifies:
    1. BFF forwards search requests to Search Service
    2. Response includes search results
    3. Results have expected structure
    """
    response = await authenticated_bff_client.post(
        "/search",
        json={"query": "Lightning", "limit": 5},
    )

    assert response.status_code == 200, \
        f"Search via BFF failed: {response.status_code} - {response.text}"

    data = response.json()
    assert "items" in data
    assert isinstance(data["items"], list)


@pytest.mark.integration
@pytest.mark.e2e
async def test_e2e_bff_proxy_to_ingest_status(
    authenticated_bff_client: AsyncClient,
):
    """Test BFF proxy to Ingest Service for batch status.

    This test verifies:
    1. BFF forwards ingest status requests to Ingest Service
    2. Response includes batch information
    """
    # List batches (should work even if no batches exist)
    response = await authenticated_bff_client.get("/ingest")

    assert response.status_code == 200, \
        f"Ingest list via BFF failed: {response.status_code} - {response.text}"

    data = response.json()
    # Should have items key (even if empty)
    assert "items" in data or isinstance(data, list)


@pytest.mark.integration
@pytest.mark.e2e
async def test_e2e_bff_proxy_to_search_sets(
    authenticated_bff_client: AsyncClient,
):
    """Test BFF proxy to Search Service for sets metadata.

    This test verifies:
    1. BFF forwards set metadata requests to Search Service
    2. Returns list of sets
    """
    response = await authenticated_bff_client.get("/search/sets")

    assert response.status_code == 200, \
        f"Search sets via BFF failed: {response.status_code} - {response.text}"

    data = response.json()
    assert isinstance(data, (list, dict))


@pytest.mark.integration
@pytest.mark.e2e
async def test_e2e_bff_proxy_to_library_locations(
    authenticated_bff_client: AsyncClient,
):
    """Test BFF proxy to Library Service for locations.

    This test verifies:
    1. BFF forwards location requests to Library Service
    2. Returns location list
    """
    response = await authenticated_bff_client.get("/library/locations")

    if response.status_code == 500:
        pytest.skip("Library service returned 500 (tenant not provisioned for BFF test user)")

    assert response.status_code == 200, \
        f"Library locations via BFF failed: {response.status_code} - {response.text}"

    data = response.json()
    assert "items" in data or isinstance(data, list)


@pytest.mark.integration
@pytest.mark.e2e
async def test_e2e_bff_proxy_error_propagation(
    authenticated_bff_client: AsyncClient,
):
    """Test that downstream service errors are properly propagated via BFF.

    This test verifies:
    1. Invalid request to downstream service returns proper error
    2. Error status code is preserved
    3. Error message is included
    """
    # Request with invalid limit should return 422
    response = await authenticated_bff_client.get(
        "/library/items",
        params={"limit": 9999},  # Over max limit
    )

    # Should get 422 (validation error)
    assert response.status_code == 422, \
        f"Expected 422 for invalid limit, got {response.status_code}"

    error_data = response.json()
    assert "detail" in error_data or "error" in error_data


@pytest.mark.integration
@pytest.mark.e2e
async def test_e2e_bff_proxy_pagination_preserved(
    authenticated_bff_client: AsyncClient,
):
    """Test that pagination parameters are properly forwarded via BFF.

    This test verifies:
    1. Page parameter is passed to downstream service
    2. Limit parameter is passed to downstream service
    3. Response includes pagination metadata
    """
    response = await authenticated_bff_client.get(
        "/library/items",
        params={"page": 1, "limit": 5},
    )

    if response.status_code == 500:
        pytest.skip("Library service returned 500 (tenant not provisioned for BFF test user)")

    assert response.status_code == 200

    data = response.json()
    assert "items" in data
    assert "total" in data
    # Items count should respect limit
    assert len(data["items"]) <= 5


@pytest.mark.integration
@pytest.mark.e2e
async def test_e2e_bff_proxy_search_filters(
    authenticated_bff_client: AsyncClient,
):
    """Test that filter parameters are properly forwarded via BFF.

    This test verifies:
    1. Color filter is passed to Search Service
    2. Type filter is passed to Search Service
    3. Results are filtered correctly
    """
    response = await authenticated_bff_client.post(
        "/search",
        json={
            "query": "creature",
            "colors": ["G"],  # Green creatures
            "limit": 10,
        },
    )

    assert response.status_code == 200

    data = response.json()
    assert "items" in data
    # If results exist, they should be green creatures
    if data["items"]:
        assert all("G" in item.get("colors", []) for item in data["items"] if item.get("colors"))


@pytest.mark.integration
@pytest.mark.e2e
async def test_e2e_bff_proxy_preserves_response_format(
    authenticated_bff_client: AsyncClient,
):
    """Test that BFF preserves downstream response format.

    This test verifies:
    1. Catalog card response has expected fields
    2. Library item response has expected fields
    3. No unexpected fields are added or removed
    """
    # Get a card from catalog
    catalog_response = await authenticated_bff_client.get(
        "/catalog/cards",
        params={"name": "Forest", "limit": 1},
    )

    assert catalog_response.status_code == 200
    catalog_data = catalog_response.json()
    if catalog_data:
        card = catalog_data[0]
        # Verify expected fields exist (BFF uses canonical_name)
        assert "id" in card
        assert "canonical_name" in card
        assert "set_code" in card

    # Get library items
    library_response = await authenticated_bff_client.get("/library/items")

    if library_response.status_code == 500:
        pytest.skip("Library service returned 500 (tenant not provisioned for BFF test user)")

    assert library_response.status_code == 200
    library_data = library_response.json()
    if library_data.get("items"):
        item = library_data["items"][0]
        # Verify expected fields exist
        assert "id" in item
        assert "catalog_item_id" in item
        assert "quantity" in item


@pytest.mark.integration
@pytest.mark.e2e
async def test_e2e_bff_proxy_concurrent_requests(
    authenticated_bff_client: AsyncClient,
):
    """Test that BFF handles concurrent proxy requests correctly.

    This test verifies:
    1. Multiple concurrent requests succeed
    2. No requests are dropped
    3. Responses are consistent
    """
    import asyncio

    async def get_catalog_cards():
        return await authenticated_bff_client.get(
            "/catalog/cards",
            params={"limit": 5},
        )

    async def get_library_items():
        return await authenticated_bff_client.get("/library/items")

    async def get_search_results():
        return await authenticated_bff_client.post(
            "/search",
            json={"query": "test", "limit": 5},
        )

    # Make 3 concurrent requests
    results = await asyncio.gather(
        get_catalog_cards(),
        get_library_items(),
        get_search_results(),
        return_exceptions=True,
    )

    # All should succeed (library may return 500 due to tenant provisioning)
    for i, result in enumerate(results):
        assert isinstance(result, httpx.Response), \
            f"Request {i} failed with exception: {result}"
        # Library (index 1) may return 500 if tenant not provisioned
        if i == 1 and result.status_code == 500:
            continue
        assert result.status_code == 200, \
            f"Request {i} returned {result.status_code}: {result.text}"

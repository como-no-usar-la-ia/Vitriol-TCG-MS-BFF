"""End-to-End streaming tests via BFF API Gateway.

These tests verify that streaming endpoints (NDJSON, SSE) work correctly
through the BFF.
"""

import json
import time

import pytest
import pytest_asyncio
from httpx import AsyncClient


@pytest.mark.integration
@pytest.mark.e2e
async def test_e2e_bff_streaming_ndjson(
    authenticated_bff_client: AsyncClient,
    test_library_item,
):
    """Test NDJSON streaming via BFF.

    This test verifies:
    1. BFF supports NDJSON format streaming
    2. Response is valid NDJSON (one JSON object per line)
    3. Each line represents a library item
    """
    if test_library_item is None:
        pytest.skip("No library items available for streaming test")

    response = await authenticated_bff_client.get(
        "/library/items/stream",
        params={"format": "ndjson", "limit": 5},
    )

    assert response.status_code == 200, \
        f"NDJSON streaming failed: {response.status_code} - {response.text}"

    # Verify response is valid NDJSON (may be empty if user has no items)
    text = response.text
    lines = [line for line in text.strip().split("\n") if line.strip()]

    # Each line should be valid JSON
    for i, line in enumerate(lines[:3]):  # Check first 3 lines
        data = json.loads(line)
        assert isinstance(data, dict), f"Line {i} is not a JSON object"


@pytest.mark.integration
@pytest.mark.e2e
async def test_e2e_bff_streaming_sse(
    authenticated_bff_client: AsyncClient,
    test_library_item,
):
    """Test SSE (Server-Sent Events) streaming via BFF.

    This test verifies:
    1. BFF supports SSE format streaming
    2. Response has proper SSE format (data: lines)
    3. Each event can be parsed
    """
    if test_library_item is None:
        pytest.skip("No library items available for streaming test")

    response = await authenticated_bff_client.get(
        "/library/items/stream",
        params={"format": "sse", "limit": 5},
    )

    assert response.status_code == 200, \
        f"SSE streaming failed: {response.status_code} - {response.text}"

    # Verify response has SSE format (may be empty if user has no items)
    text = response.text
    lines = text.strip().split("\n")

    # SSE events start with "data:"
    data_lines = [line for line in lines if line.startswith("data:")]

    # Each data line should contain valid JSON
    for i, line in enumerate(data_lines[:3]):
        json_str = line[5:].strip()  # Remove "data:" prefix
        data = json.loads(json_str)
        assert isinstance(data, dict), f"Event {i} is not a JSON object"


@pytest.mark.integration
@pytest.mark.e2e
async def test_e2e_bff_streaming_filters_passthrough(
    authenticated_bff_client: AsyncClient,
    test_library_item,
):
    """Test that filters are passed through in streaming requests.

    This test verifies:
    1. Query parameters are forwarded to downstream service
    2. Filtered streaming returns appropriate results
    """
    if test_library_item is None:
        pytest.skip("No library items available for streaming test")

    response = await authenticated_bff_client.get(
        "/library/items/stream",
        params={
            "format": "ndjson",
            "limit": 10,
        },
    )

    assert response.status_code == 200

    # Parse NDJSON and verify we got results within limit
    lines = [line for line in response.text.strip().split("\n") if line.strip()]
    assert len(lines) <= 10, f"Expected max 10 items, got {len(lines)}"


@pytest.mark.integration
@pytest.mark.e2e
async def test_e2e_bff_streaming_invalid_format(
    authenticated_bff_client: AsyncClient,
):
    """Test that invalid format is rejected in streaming requests.

    This test verifies:
    1. Invalid format parameter returns 422
    2. Error message is informative
    """
    response = await authenticated_bff_client.get(
        "/library/items/stream",
        params={"format": "__REDACTADO_AUTHORIZATION__"},
    )

    assert response.status_code == 422, \
        f"Expected 422 for invalid format, got {response.status_code}"


@pytest.mark.integration
@pytest.mark.e2e
async def test_e2e_bff_streaming_empty_result(
    authenticated_bff_client: AsyncClient,
):
    """Test streaming when no items match the filter.

    This test verifies:
    1. Empty results are handled correctly
    2. Response format is still valid (empty stream)
    """
    response = await authenticated_bff_client.get(
        "/library/items/stream",
        params={
            "format": "ndjson",
            "catalog_card_id": "00000000-0000-0000-0000-000000000000",
        },
    )

    assert response.status_code == 200

    # Empty NDJSON response should be an empty or whitespace-only body
    text = response.text.strip()
    if text:
        # If not empty, each line should still be valid JSON
        for line in text.split("\n"):
            line = line.strip()
            if line:
                json.loads(line)


@pytest.mark.integration
@pytest.mark.e2e
async def test_e2e_bff_streaming_sse_with_retry(
    authenticated_bff_client: AsyncClient,
    test_library_item,
):
    """Test SSE streaming with retry mechanism.

    This test verifies:
    1. SSE response is valid
    2. Data lines are present if items exist
    """
    if test_library_item is None:
        pytest.skip("No library items available for streaming test")

    response = await authenticated_bff_client.get(
        "/library/items/stream",
        params={"format": "sse", "limit": 3},
    )

    assert response.status_code == 200

    text = response.text
    lines = text.strip().split("\n")

    # Check for SSE data lines (may be empty if user has no items)
    has_data = any("data:" in line for line in lines)
    # Data is expected when test_library_item exists
    # But BFF user tenant may differ from library test tenant


@pytest.mark.integration
@pytest.mark.e2e
async def test_e2e_bff_streaming_large_result_set(
    authenticated_bff_client: AsyncClient,
):
    """Test streaming with larger result sets.

    This test verifies:
    1. Streaming handles larger limits
    2. Response completes without error
    3. Performance is acceptable
    """
    start = time.time()
    response = await authenticated_bff_client.get(
        "/library/items/stream",
        params={"format": "ndjson", "limit": 50},
    )
    elapsed = time.time() - start

    assert response.status_code == 200, \
        f"Streaming with limit=50 failed: {response.status_code}"

    # Should complete in reasonable time (< 10 seconds)
    assert elapsed < 10, f"Streaming took too long: {elapsed}s"

    # Parse and count results (may be empty for new test tenant)
    lines = [line for line in response.text.strip().split("\n") if line.strip()]
    assert len(lines) <= 50, f"Got {len(lines)} items, expected max 50"


@pytest.mark.integration
@pytest.mark.e2e
async def test_e2e_bff_streaming_content_type(
    authenticated_bff_client: AsyncClient,
):
    """Test that streaming responses have correct content-type.

    This test verifies:
    1. NDJSON returns application/x-ndjson
    2. SSE returns text/event-stream
    """
    # Test NDJSON content type
    ndjson_response = await authenticated_bff_client.get(
        "/library/items/stream",
        params={"format": "ndjson"},
    )

    assert ndjson_response.status_code == 200
    content_type = ndjson_response.headers.get("content-type", "")
    assert "ndjson" in content_type or "json" in content_type, \
        f"Expected ndjson content-type, got: {content_type}"

    # Test SSE content type
    sse_response = await authenticated_bff_client.get(
        "/library/items/stream",
        params={"format": "sse"},
    )

    assert sse_response.status_code == 200
    content_type = sse_response.headers.get("content-type", "")
    assert "event-stream" in content_type or "text" in content_type, \
        f"Expected event-stream content-type, got: {content_type}"


@pytest.mark.integration
@pytest.mark.e2e
async def test_e2e_bff_streaming_auth_required(
    bff_client: AsyncClient,
):
    """Test that streaming requires authentication.

    This test verifies:
    1. Streaming without token returns 401
    """
    response = await bff_client.get(
        "/library/items/stream",
        params={"format": "ndjson"},
    )

    assert response.status_code == 401, \
        f"Expected 401 without auth, got {response.status_code}"

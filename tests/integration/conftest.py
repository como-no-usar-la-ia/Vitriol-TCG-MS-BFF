"""Configuration and fixtures for BFF integration tests.

These tests verify BFF integration with real downstream services.
Requires services to be running on their default ports.
"""

import asyncio
import os
from collections.abc import AsyncGenerator, Generator
from typing import Any
from uuid import UUID, uuid4

import httpx
import pytest
import pytest_asyncio
from httpx import AsyncClient

# Mark all tests in this directory as integration tests
pytestmark = pytest.mark.integration


# ================================================================================
# Configuration
# ================================================================================

# Default service URLs (can be overridden with env vars)
CATALOG_SERVICE_URL = os.getenv(
    "CATALOG_SERVICE_URL",
    "http://localhost:8001"
)
LIBRARY_SERVICE_URL = os.getenv(
    "LIBRARY_SERVICE_URL",
    "http://localhost:8002"
)
SEARCH_SERVICE_URL = os.getenv(
    "SEARCH_SERVICE_URL",
    "http://localhost:8004"
)
INGEST_SERVICE_URL = os.getenv(
    "INGEST_SERVICE_URL",
    "http://localhost:8003"
)
BFF_SERVICE_URL = os.getenv(
    "BFF_SERVICE_URL",
    "http://localhost:8000"
)

# Test tenant and user IDs
# Using existing tenant from database
TEST_TENANT_ID = UUID("692d4aea-ccbd-4228-90f9-00b258e6e1af")  # "default" tenant
TEST_USER_ID = UUID("00000000-0000-0000-0000-000000000001")


# ================================================================================
# Service Health Check Fixtures
# ================================================================================

@pytest_asyncio.fixture(scope="session")
async def verify_catalog_service() -> AsyncGenerator[bool, None]:
    """Verify Catalog Service is running and accessible."""
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            # Catalog Service uses root endpoint for health
            response = await client.get(f"{CATALOG_SERVICE_URL}/")
            is_healthy = response.status_code == 200
            if not is_healthy:
                pytest.skip("Catalog Service is not healthy")
            yield True
    except Exception as e:
        pytest.skip(f"Catalog Service not accessible: {e}")


@pytest_asyncio.fixture(scope="session")
async def verify_library_service() -> AsyncGenerator[bool, None]:
    """Verify Library Service is running and accessible."""
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            response = await client.get(f"{LIBRARY_SERVICE_URL}/health")
            is_healthy = response.status_code == 200
            if not is_healthy:
                pytest.skip("Library Service is not healthy")
            yield True
    except Exception as e:
        pytest.skip(f"Library Service not accessible: {e}")


@pytest_asyncio.fixture(scope="session")
async def verify_search_service() -> AsyncGenerator[bool, None]:
    """Verify Search Service is running and accessible."""
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            # Search Service health check is now at /health (consistent with other services)
            response = await client.get(f"{SEARCH_SERVICE_URL}/health")
            is_healthy = response.status_code == 200
            if not is_healthy:
                pytest.skip("Search Service is not healthy")
            yield True
    except Exception as e:
        pytest.skip(f"Search Service not accessible: {e}")


@pytest_asyncio.fixture(scope="session")
async def verify_ingest_service() -> AsyncGenerator[bool, None]:
    """Verify Ingest Service is running and accessible."""
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            response = await client.get(f"{INGEST_SERVICE_URL}/health")
            is_healthy = response.status_code == 200
            if not is_healthy:
                pytest.skip("Ingest Service is not healthy")
            yield True
    except Exception as e:
        pytest.skip(f"Ingest Service not accessible: {e}")


# ================================================================================
# HTTP Client Fixtures for Real Services
# ================================================================================

@pytest_asyncio.fixture(scope="function")
async def catalog_client(
    verify_catalog_service,
) -> AsyncGenerator[httpx.AsyncClient, None]:
    """Create HTTP client for Catalog Service.

    This client connects to the real Catalog Service running on
    localhost:8001 (or CATALOG_SERVICE_URL env var).
    """
    async with httpx.AsyncClient(
        base_url=CATALOG_SERVICE_URL,
        timeout=httpx.Timeout(30.0),
    ) as client:
        # Add default headers for tenant/user context
        client.headers.update({
            "X-Tenant-ID": str(TEST_TENANT_ID),
            "X-User-ID": str(TEST_USER_ID),
        })
        yield client


@pytest_asyncio.fixture(scope="function")
async def library_client(
    verify_library_service,
) -> AsyncGenerator[httpx.AsyncClient, None]:
    """Create HTTP client for Library Service.

    This client connects to the real Library Service running on
    localhost:8002 (or LIBRARY_SERVICE_URL env var).
    """
    async with httpx.AsyncClient(
        base_url=LIBRARY_SERVICE_URL,
        timeout=httpx.Timeout(30.0),
    ) as client:
        client.headers.update({
            "X-Tenant-ID": str(TEST_TENANT_ID),
            "X-User-ID": str(TEST_USER_ID),
        })
        yield client


@pytest_asyncio.fixture(scope="function")
async def search_client(
    verify_search_service,
) -> AsyncGenerator[httpx.AsyncClient, None]:
    """Create HTTP client for Search Service.

    This client connects to the real Search Service running on
    localhost:8004 (or SEARCH_SERVICE_URL env var).
    """
    async with httpx.AsyncClient(
        base_url=SEARCH_SERVICE_URL,
        timeout=httpx.Timeout(30.0),
    ) as client:
        client.headers.update({
            "X-Tenant-ID": str(TEST_TENANT_ID),
            "X-User-ID": str(TEST_USER_ID),
        })
        yield client


@pytest_asyncio.fixture(scope="function")
async def ingest_client(
    verify_ingest_service,
) -> AsyncGenerator[httpx.AsyncClient, None]:
    """Create HTTP client for Ingest Service.

    This client connects to the real Ingest Service running on
    localhost:8003 (or INGEST_SERVICE_URL env var).
    """
    async with httpx.AsyncClient(
        base_url=INGEST_SERVICE_URL,
        timeout=httpx.Timeout(30.0),
    ) as client:
        client.headers.update({
            "X-Tenant-ID": str(TEST_TENANT_ID),
            "X-User-ID": str(TEST_USER_ID),
        })
        yield client


# ================================================================================
# Test Data Fixtures
# ================================================================================

@pytest.fixture
def sample_catalog_card() -> dict[str, Any]:
    """Create sample catalog card data for testing."""
    return {
        "id": str(uuid4()),
        "game_id": str(UUID("00000000-0000-0000-0000-000000000001")),
        "set_id": "lea",
        "set_name": "Limited Edition Alpha",
        "name": "Lightning Bolt",
        "canonical_name": "Lightning Bolt",
        "colors": ["R"],
        "color_identity": ["R"],
        "mana_cost": "{R}",
        "cmc": 1.0,
        "type_line": "Instant",
        "oracle_text": "Deal 3 damage to any target.",
        "rarity": "common",
        "power": None,
        "toughness": None,
        "loyalty": None,
        "artist": "Christopher Rush",
        "collector_number": "74",
        "released_at": "1993-08-05",
        "prices": {
            "usd": "2.50",
            "usd_foil": "15.00",
            "eur": "2.00",
        },
    }


@pytest.fixture
def sample_library_item() -> dict[str, Any]:
    """Create sample library item data for testing."""
    return {
        "id": str(uuid4()),
        "catalog_item_id": str(uuid4()),
        "quantity": 4,
        "condition": "near_mint",
        "language": "en",
        "foil": False,
        "location_id": None,
        "purchase_price": 2.50,
        "notes": "From Alpha starter deck",
    }


@pytest.fixture
def sample_ingestion_item() -> dict[str, Any]:
    """Create sample ingestion item data for testing."""
    return {
        "raw_text": "Lightning Bolt",
        "quantity": 4,
        "set_code": "lea",
        "condition": "near_mint",
        "foil": False,
        "language": "en",
    }


# ================================================================================
# Helper Functions
# ================================================================================

async def wait_for_service(
    service_url: str,
    max_retries: int = 30,
    retry_interval: float = 1.0,
) -> bool:
    """Wait for a service to become healthy.

    Args:
        service_url: Base URL of the service
        max_retries: Maximum number of retries
        retry_interval: Seconds to wait between retries

    Returns:
        True if service is healthy, False otherwise
    """
    async with httpx.AsyncClient(timeout=5.0) as client:
        for _ in range(max_retries):
            try:
                response = await client.get(f"{service_url}/health")
                if response.status_code == 200:
                    return True
            except Exception:
                pass
            await asyncio.sleep(retry_interval)
    return False


def assert_valid_catalog_card(card: dict[str, Any]) -> None:
    """Assert that a catalog card object has valid structure.

    Args:
        card: Catalog card dictionary from API response

    Raises:
        AssertionError: If card structure is invalid
    """
    required_fields = ["id", "canonical_name", "set_code", "rarity"]
    for field in required_fields:
        assert field in card, f"Missing required field: {field}"
    assert isinstance(card["id"], str), "Card ID must be a string"
    assert isinstance(card["canonical_name"], str), "Card name must be a string"


def assert_valid_library_item(item: dict[str, Any]) -> None:
    """Assert that a library item object has valid structure.

    Args:
        item: Library item dictionary from API response

    Raises:
        AssertionError: If item structure is invalid
    """
    required_fields = ["id", "catalog_item_id", "quantity"]
    for field in required_fields:
        assert field in item, f"Missing required field: {field}"
    assert isinstance(item["id"], str), "Item ID must be a string"
    assert isinstance(item["quantity"], int), "Quantity must be an integer"
    assert item["quantity"] > 0, "Quantity must be positive"


# ================================================================================
# Test Data Fixtures - Create real data in services
# ================================================================================

@pytest_asyncio.fixture(scope="function")
async def test_library_item(
    library_client: AsyncClient,
    catalog_client: AsyncClient,
) -> dict[str, Any] | None:
    """Create a test library item for testing.

    This fixture creates a real item in Library Service that can be used
    for tests that need existing data (get by ID, update, delete, etc.).

    Returns:
        Library item dictionary if created successfully, None otherwise
    """
    catalog_card_id = None

    # Try to get any valid catalog item from catalog service
    for search_name in ["Forest", "Lightning Bolt", "Island", None]:
        params = {"game_code": "mtg", "limit": 1}
        if search_name:
            params["name"] = search_name
        catalog_resp = await catalog_client.get("/catalog/items", params=params)
        if catalog_resp.status_code == 200:
            catalog_data = catalog_resp.json()
            if catalog_data and len(catalog_data) > 0:
                catalog_card_id = str(catalog_data[0]["id"])
                break

    # Fallback: Library Service accepts any catalog_card_id (UUID v5 derived)
    if not catalog_card_id:
        catalog_card_id = f"test-card-{uuid4()}"

    # Create library item
    create_resp = await library_client.post(
        "/library/items",
        json={
            "catalog_card_id": catalog_card_id,
            "quantity": 4,
        },
    )

    if create_resp.status_code == 201:
        return create_resp.json()

    # If conflict or other error, try to find existing item
    list_resp = await library_client.get("/library", params={"limit": 100})
    if list_resp.status_code == 200:
        list_data = list_resp.json()
        if list_data.get("items"):
            for item in list_data["items"]:
                return item

    return None


@pytest_asyncio.fixture(scope="function")
async def test_library_location(
    library_client: AsyncClient,
) -> dict[str, Any] | None:
    """Create a test library location for testing.

    This fixture creates a real location in Library Service.

    Returns:
        Location dictionary if created successfully, None otherwise
    """
    unique_name = f"Test Binder {uuid4().hex[:8]}"
    create_resp = await library_client.post(
        "/library/locations",
        json={
            "name": unique_name,
            "location_type": "binder",
            "description": "Test location for integration tests",
        },
    )

    if create_resp.status_code == 201:
        return create_resp.json()

    return None


@pytest_asyncio.fixture(scope="function")
async def test_library_item_with_location(
    test_library_item: dict[str, Any] | None,
    test_library_location: dict[str, Any] | None,
    library_client: AsyncClient,
) -> dict[str, Any] | None:
    """Create a test library item and move it to a location.

    This fixture creates both an item and a location, then moves the item
    to the location for testing location-based operations.

    Returns:
        Dictionary with item and location if successful, None otherwise
    """
    if not test_library_item or not test_library_location:
        return None

    # Move item to location
    move_resp = await library_client.put(
        f"/library/items/{test_library_item['id']}/location",
        json={"location_id": test_library_location["id"]},
    )

    if move_resp.status_code == 200:
        return {
            "item": test_library_item,
            "location": test_library_location,
        }

    return None


# ================================================================================
# BFF Gateway Fixtures - For testing via BFF API Gateway
# ================================================================================

@pytest_asyncio.fixture(scope="session")
async def verify_bff_service() -> AsyncGenerator[bool, None]:
    """Verify BFF Service is running and accessible."""
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            response = await client.get(f"{BFF_SERVICE_URL}/health")
            is_healthy = response.status_code == 200
            if not is_healthy:
                pytest.skip("BFF Service is not healthy")
            yield True
    except Exception as e:
        pytest.skip(f"BFF Service not accessible: {e}")


@pytest_asyncio.fixture(scope="function")
async def bff_client(
    verify_bff_service,
) -> AsyncGenerator[httpx.AsyncClient, None]:
    """Create HTTP client for BFF API Gateway.

    This client connects to the BFF Service running on
    localhost:8000 (or BFF_SERVICE_URL env var).
    """
    async with httpx.AsyncClient(
        base_url=f"{BFF_SERVICE_URL}/api/v1",
        timeout=httpx.Timeout(30.0),
    ) as client:
        yield client


@pytest_asyncio.fixture(scope="function")
async def authenticated_bff_client(
    bff_client: AsyncClient,
) -> AsyncGenerator[httpx.AsyncClient, None]:
    """Create authenticated HTTP client for BFF API Gateway.

    This fixture registers a test user, logs in, and adds the JWT token
    to the client headers. The client can then be used to access
    protected endpoints.

    Returns:
        AsyncClient with Authorization header set
    """
    # Generate unique test user credentials
    test_username = f"testuser_{uuid4().hex[:8]}"
    test_email = f"test_{uuid4().hex[:8]}@test.com"
    # Use a password without special chars to avoid escaping issues
    test_password = f"SecurePass{uuid4().hex[:4]}X9"

    # Register the test user
    register_response = await bff_client.post(
        "/auth/register",
        json={
            "email": test_email,
            "password": test_password,
            "username": test_username,
        },
    )

    # Always try to login after registration
    # (even if registration failed, user might exist)
    login_response = await bff_client.post(
        "/auth/login",
        json={
            "email": test_email,
            "password": test_password,
        },
    )

    if login_response.status_code != 200:
        pytest.skip(f"Could not authenticate test user: {login_response.text}")

    token_data = login_response.json()
    access_token = token_data.get("access_token")

    if not access_token:
        pytest.skip("No access token in login response")

    # Set Authorization header
    bff_client.headers["Authorization"] = f"Bearer {access_token}"

    yield bff_client

    # Clean up - remove Authorization header
    bff_client.headers.pop("Authorization", None)


# ================================================================================
# Authentication Helper Functions
# ================================================================================

async def register_test_user(
    client: AsyncClient,
    email: str | None = None,
    password: str | None = None,
    username: str | None = None,
) -> dict[str, Any] | None:
    """Register a test user.

    Args:
        client: HTTP client
        email: Email address (generated if not provided)
        password: Password (generated if not provided)
        username: Username (generated if not provided)

    Returns:
        Response data if successful, None otherwise
    """
    if not email:
        email = f"test_{uuid4().hex[:8]}@test.com"
    if not password:
        password = f"SecurePass{uuid4().hex[:4]}X9"
    if not username:
        username = f"testuser_{uuid4().hex[:8]}"
    """Register a test user.

    Args:
        client: HTTP client
        email: Email address (generated if not provided)
        password: Password (default: __REDACTADO_PASSWORD__!)
        username: Username (generated if not provided)

    Returns:
        Response data if successful, None otherwise
    """
    if not email:
        email = f"test_{uuid4().hex[:8]}@test.com"
    if not username:
        username = f"testuser_{uuid4().hex[:8]}"

    response = await client.post(
        "/auth/register",
        json={
            "email": email,
            "password": password,
            "username": username,
        },
    )

    if response.status_code in [200, 201]:
        return response.json()
    return None


async def login_test_user(
    client: AsyncClient,
    email: str | None = None,
    password: str | None = None,
) -> dict[str, Any] | None:
    """Login a test user and get tokens.

    Args:
        client: HTTP client
        email: Email address
        password: Password

    Returns:
        Token data if successful, None otherwise
    """
    if not email:
        email = f"test_{uuid4().hex[:8]}@test.com"
    if not password:
        password = f"SecurePass{uuid4().hex[:4]}X9"
    """Login a test user and get tokens.

    Args:
        client: HTTP client
        email: Email address
        password: Password

    Returns:
        Token data if successful, None otherwise
    """
    response = await client.post(
        "/auth/login",
        json={
            "email": email,
            "password": password,
        },
    )

    if response.status_code == 200:
        return response.json()
    return None


def get_auth_headers(token: str) -> dict[str, str]:
    """Get headers with Authorization token.

    Args:
        token: JWT access token

    Returns:
        Dictionary with Authorization header
    """
    return {"Authorization": f"Bearer {token}"}

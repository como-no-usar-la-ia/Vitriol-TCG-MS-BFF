"""Configuration and fixtures for BFF integration tests.

These tests verify BFF integration with real downstream services.
Requires services to be running on their default ports.

**Nginx Mode (Production Simulation):**
To test through Nginx reverse proxy (simulating production deployment):
    USE_NGINX=true NGINX_URL=http://localhost pytest tests/integration/

This routes all requests through Nginx which validates:
- Reverse proxy configuration
- Rate limiting
- Security headers
- Timeouts
- All production-like routing

**Direct Mode (Development):**
Default behavior - connects directly to service ports:
    pytest tests/integration/
"""

import asyncio
import os
from collections.abc import AsyncGenerator
from typing import Any
from uuid import UUID, uuid4

import httpx
import pytest
import pytest_asyncio
from httpx import AsyncClient
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

# Mark all tests in this directory as integration tests
pytestmark = pytest.mark.integration


# ================================================================================
# Test Database Configuration
# ================================================================================

# Test database URL (can be overridden with env var).
# VIT-49: los tests NUNCA operan sobre la DB dev "mtcg" — default y guard
# garantizan que toda invocación (directa o vía infra/.env.test) resuelva
# mtcg_test. Apuntar a dev aborta la sesión con error, antes de conectar.
TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+asyncpg://__REDACTADO_URL_CON_CREDENCIAL_DE_MICROSERVICES_SEAR__@localhost:5432/mtcg_test"
)

_resolved_test_db_name = make_url(TEST_DATABASE_URL).database
if _resolved_test_db_name == "mtcg":
    raise RuntimeError(
        "TEST_DATABASE_URL apunta a la DB de desarrollo "
        f"({_resolved_test_db_name!r} en {TEST_DATABASE_URL!r}). "
        "Los tests deben usar la DB de test (mtcg_test); ver infra/.env.test. "
        "Abortando para no escribir en dev (VIT-49)."
    )

# Test database engine
test_engine = create_async_engine(
    TEST_DATABASE_URL,
    echo=False,
    poolclass=NullPool,  # Don't maintain connections between tests
)


# ================================================================================
# Configuration
# ================================================================================

# Nginx mode - set to "true" to route all traffic through Nginx reverse proxy
# This simulates production deployment where all requests go through the API Gateway
USE_NGINX = os.getenv("USE_NGINX", "false").lower() == "true"
NGINX_URL = os.getenv("NGINX_URL", "http://localhost:8888")

# Default service URLs (can be overridden with env vars)
# When USE_NGINX=true, URLs point to Nginx routes instead of direct service ports
CATALOG_SERVICE_URL = os.getenv(
    "CATALOG_SERVICE_URL",
    f"{NGINX_URL}/catalog" if USE_NGINX else "http://localhost:8001"
)
LIBRARY_SERVICE_URL = os.getenv(
    "LIBRARY_SERVICE_URL",
    f"{NGINX_URL}/library" if USE_NGINX else "http://localhost:8002"
)
SEARCH_SERVICE_URL = os.getenv(
    "SEARCH_SERVICE_URL",
    f"{NGINX_URL}/search" if USE_NGINX else "http://localhost:8004"
)
INGEST_SERVICE_URL = os.getenv(
    "INGEST_SERVICE_URL",
    f"{NGINX_URL}/ingest" if USE_NGINX else "http://localhost:8003"
)
BFF_SERVICE_URL = os.getenv(
    "BFF_SERVICE_URL",
    f"{NGINX_URL}/api/v1" if USE_NGINX else "http://localhost:8000"
)

# BFF base URL for client (already includes /api/v1 when using Nginx)
# When USE_NGINX=true, BFF_SERVICE_URL already has /api/v1 path
# When USE_NGINX=false, we need to add /api/v1 to direct service URL
BFF_BASE_URL = BFF_SERVICE_URL if USE_NGINX else f"{BFF_SERVICE_URL}/api/v1"

# Test tenant and user IDs
# Will be resolved from database to get actual UUID for "default" tenant
# This avoids issues with services that require UUID format
TEST_TENANT_CODE = "default"
TEST_USER_ID = UUID("00000000-0000-0000-0000-000000000001")

# Resolved tenant ID (inyectado via fixture resolve_tenant_id, no usar global)


# ================================================================================
# Service Health Check Fixtures
# ================================================================================

@pytest_asyncio.fixture(scope="session")
async def verify_catalog_service() -> AsyncGenerator[bool, None]:
    """Verify Catalog Service is running and accessible.

    In Nginx mode, accepts 404 as healthy (service running but no data for tenant).
    In direct mode, checks /health endpoint directly.
    """
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            if USE_NGINX:
                # In Nginx mode: 404 is acceptable (catalog may be empty for tenant)
                # Just verify Nginx routes to catalog successfully
                response = await client.get(
                    f"{CATALOG_SERVICE_URL}/health",
                    headers={"X-Tenant-ID": str(TEST_TENANT_CODE)}  # Use code, not ID
                )
                is_healthy = response.status_code in [200, 404]
            else:
                # Direct mode - check /health endpoint
                response = await client.get(f"{CATALOG_SERVICE_URL}/health")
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
            if USE_NGINX:
                # In Nginx mode, test through proxy (with tenant header)
                response = await client.get(
                    f"{LIBRARY_SERVICE_URL}/items",
                    headers={"X-Tenant-ID": TEST_TENANT_CODE}
                )
                is_healthy = response.status_code in [200, 401]  # 401 = unauthorized (no tenant)
            else:
                # Direct mode - check health endpoint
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
            if USE_NGINX:
                # In Nginx mode, test through proxy (with tenant header)
                response = await client.get(
                    f"{SEARCH_SERVICE_URL}/sets",
                    headers={"X-Tenant-ID": TEST_TENANT_CODE}
                )
                is_healthy = response.status_code in [200, 404]  # 404 = no data
            else:
                # Direct mode - check health endpoint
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
            if USE_NGINX:
                # In Nginx mode, test through proxy (with tenant header)
                response = await client.get(
                    f"{INGEST_SERVICE_URL}/batches",
                    headers={"X-Tenant-ID": TEST_TENANT_CODE}
                )
                is_healthy = response.status_code in [200, 401]  # 401 = unauthorized
            else:
                # Direct mode - check /health endpoint
                response = await client.get(f"{INGEST_SERVICE_URL}/health")
                is_healthy = response.status_code == 200
            if not is_healthy:
                pytest.skip("Ingest Service is not healthy")
            yield True
    except Exception as e:
        pytest.skip(f"Ingest Service not accessible: {e}")


# ================================================================================
# Tenant ID Resolution Fixture
# ================================================================================

@pytest_asyncio.fixture(scope="session")
async def integration_db_engine():
    """Create database engine for test database session."""
    yield test_engine


@pytest_asyncio.fixture(scope="session")
async def integration_db_session(
    integration_db_engine,
) -> AsyncGenerator[AsyncSession, None]:
    """Create database session for integration tests.

    Uses real test database (not mocked) to resolve tenant UUID.
    Session scope to allow resolve_tenant_id to use it.
    """
    async_session = async_sessionmaker(
        integration_db_engine,
        class_=AsyncSession,
        expire_on_commit=False,
    )

    async with async_session() as session:
        yield session
        # Rollback but don't delete - tests are responsible for cleanup
        await session.rollback()


@pytest_asyncio.fixture(scope="session")
async def resolve_tenant_id(
    integration_db_session: AsyncSession,
) -> str:
    """Resolve the actual UUID for the 'default' tenant code.

    Services require UUID format for X-Tenant-ID header, not the code string.
    This fixture queries the database to get the actual UUID, creating the tenant
    if it doesn't exist.

    Note: integration_db_session is an AsyncSession from BFF's conftest,
    which connects to the test database (mtcg_test).
    """
    result = await integration_db_session.execute(
        text("SELECT id FROM tenant WHERE code = :tenant_code"),
        {"tenant_code": TEST_TENANT_CODE}
    )
    tenant_row = result.first()

    if not tenant_row:
        # Create the tenant if it doesn't exist
        import uuid
        tenant_id = str(uuid.uuid4())
        await integration_db_session.execute(
            text("""
                INSERT INTO tenant (id, code, name, is_active, settings, created_at, updated_at)
                VALUES (:id, :code, :name, true, '{}'::jsonb, NOW(), NOW())
                ON CONFLICT (code) DO NOTHING
            """),
            {"id": tenant_id, "code": TEST_TENANT_CODE, "name": "Default Test Tenant"}
        )
        await integration_db_session.commit()
    else:
        tenant_id = str(tenant_row[0])

    # Store globally for other fixtures to use
    return tenant_id


# ================================================================================
# HTTP Client Fixtures for Real Services
# ================================================================================

@pytest_asyncio.fixture(scope="function")
async def catalog_client(
    verify_catalog_service,
    resolve_tenant_id: str,
) -> AsyncGenerator[httpx.AsyncClient, None]:
    """Create HTTP client for Catalog Service.

    This client connects to the real Catalog Service.
    - Direct: localhost:8001
    - Via Nginx (USE_NGINX=true): localhost/catalog
    """
    async with httpx.AsyncClient(
        base_url=CATALOG_SERVICE_URL,
        timeout=httpx.Timeout(30.0),
    ) as client:
        # Add default headers for tenant/user context
        # Use resolved UUID tenant ID, not code string
        client.headers.update({
            "X-Tenant-ID": resolve_tenant_id,
            "X-User-ID": str(TEST_USER_ID),
        })
        yield client


@pytest_asyncio.fixture(scope="function")
async def library_client(
    verify_library_service,
    resolve_tenant_id: str,
) -> AsyncGenerator[httpx.AsyncClient, None]:
    """Create HTTP client for Library Service.

    This client connects to the real Library Service.
    - Direct: localhost:8002
    - Via Nginx (USE_NGINX=true): localhost/library
    """
    async with httpx.AsyncClient(
        base_url=LIBRARY_SERVICE_URL,
        timeout=httpx.Timeout(30.0),
    ) as client:
        client.headers.update({
            "X-Tenant-ID": resolve_tenant_id,
            "X-User-ID": str(TEST_USER_ID),
        })
        yield client


@pytest_asyncio.fixture(scope="function")
async def search_client(
    verify_search_service,
    resolve_tenant_id: str,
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
            "X-Tenant-ID": resolve_tenant_id,
            "X-User-ID": str(TEST_USER_ID),
        })
        yield client


@pytest_asyncio.fixture(scope="function")
async def ingest_client(
    verify_ingest_service,
    resolve_tenant_id: str,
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
            "X-Tenant-ID": resolve_tenant_id,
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
    """Verify BFF Service is running and accessible.

    When USE_NGINX=true, connects through Nginx reverse proxy.
    When USE_NGINX=false, connects directly to BFF service port.
    """
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            # Health endpoint is at /health (not /api/v1/health)
            # Use BFF_SERVICE_URL which points to the base service URL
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
        base_url=BFF_BASE_URL,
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

    # Register the test user (el resultado no se usa: siempre se intenta login)
    await bff_client.post(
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

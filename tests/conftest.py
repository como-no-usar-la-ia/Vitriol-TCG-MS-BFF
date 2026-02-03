"""Pytest configuration and fixtures for BFF Service tests."""

from collections.abc import AsyncGenerator, Generator
import os
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from httpx import AsyncClient

# Set testing flag before any imports
os.environ["TESTING"] = "true"


@pytest.fixture
def mock_user():
    """Create a mock user for testing."""
    from bff_service.api.dependencies import CurrentUser

    return CurrentUser(
        user_id=UUID("00000000-0000-0000-0000-000000000001"),
        tenant_id=UUID("00000000-0000-0000-0000-000000000001"),
        email="test@example.com",
        role="user",
    )


@pytest.fixture
def app():
    """Create FastAPI app instance for testing."""
    from bff_service.main import create_app
    return create_app()


@pytest.fixture
def client(app) -> Generator[TestClient, None, None]:
    """Create test client for synchronous tests.

    This fixture provides a TestClient that makes synchronous requests
    to the FastAPI app. Use this for tests that don't require async.

    Example:
        def test_health(client):
            response = client.get("/health")
            assert response.status_code == 200
    """
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
async def async_client(app) -> AsyncGenerator[AsyncClient, None]:
    """Create async test client for async tests.

    This fixture provides an AsyncClient that makes async requests
    to the FastAPI app. Use this for tests that require async.

    Example:
        async def test_health(async_client):
            response = await async_client.get("/health")
            assert response.status_code == 200
    """
    async with AsyncClient(app=app, base_url="http://test") as ac:
        yield ac


@pytest.fixture
def test_app(app):
    """Create FastAPI app instance for testing without rate limiting."""
    # Ensure rate limiting is disabled
    os.environ["BFF_RATE_LIMIT_ENABLED"] = "false"
    return app


@pytest.fixture
async def redis_client():
    """Create Redis client for testing."""
    import redis.asyncio as redis

    # Use separate database for tests
    client = redis.Redis(host="localhost", port=6379, db=15, decode_responses=True)

    # Clear database before tests
    await client.flushdb()

    yield client

    # Clean up after tests
    await client.flushdb()
    await client.close()


@pytest.fixture
async def test_app_with_rate_limit(redis_client):
    """Create FastAPI app instance with rate limiting enabled."""
    # Enable rate limiting with test configuration
    os.environ["BFF_RATE_LIMIT_ENABLED"] = "true"
    os.environ["BFF_RATE_LIMIT_REDIS_URL"] = "redis://localhost:6379/15"
    os.environ["BFF_RATE_LIMIT_PER_IP"] = "5"
    os.environ["BFF_RATE_LIMIT_PER_USER"] = "100"
    os.environ["BFF_RATE_LIMIT_PER_TENANT"] = "1000"

    # Create new app with rate limiting enabled
    from bff_service.main import create_app

    app = create_app()

    yield app

    # Clean up rate limit keys
    await redis_client.flushdb()

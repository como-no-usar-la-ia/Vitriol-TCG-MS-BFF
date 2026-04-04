"""Pytest configuration and fixtures for BFF Service tests."""

from collections.abc import AsyncGenerator, Generator
from unittest.mock import AsyncMock, MagicMock
import os

import pytest
from fastapi.testclient import TestClient
from httpx import AsyncClient

# Set testing flag before any imports
os.environ["TESTING"] = "true"


@pytest.fixture
def db_session():
    """Create a mock database session for testing services.

    This fixture provides a mock session that can be used to test
    service methods that require database access without needing
    a real database connection.

    Example:
        def test_service_method(db_session):
            service = MyService(session=db_session)
            result = await service.my_method()
    """
    from unittest.mock import AsyncMock, MagicMock

    class MockDBSession:
        """Mock database session that properly handles async calls."""

        def __init__(self):
            self.add = MagicMock()
            self.flush = AsyncMock()
            self.commit = AsyncMock()
            self.rollback = AsyncMock()
            self.refresh = AsyncMock()
            self.expunge = MagicMock()
            self._execute_result = None

        def set_execute_result(self, result):
            """Set the result for execute() calls."""
            self._execute_result = result

        async def execute(self, statement):
            """Mock execute that returns the preset result."""
            if self._execute_result is not None:
                return self._execute_result
            # Default empty result
            mock_result = MagicMock()
            mock_result.scalar_one_or_none = MagicMock(return_value=None)
            mock_result.first = MagicMock(return_value=None)
            return mock_result

    return MockDBSession()


@pytest.fixture
def mock_user():
    """Create a mock user for testing.

    Centralized fixture — do NOT redefine locally in test files.
    CurrentUser expects str for user_id/tenant_id (from JWT claims).
    """
    from bff_service.api.dependencies import CurrentUser

    return CurrentUser(
        user_id="00000000-0000-0000-0000-000000000001",
        tenant_id="00000000-0000-0000-0000-000000000001",
        email="test@example.com",
        role="user",
    )


@pytest.fixture
def mock_admin_user():
    """Create a mock admin user for testing."""
    from bff_service.api.dependencies import CurrentUser

    return CurrentUser(
        user_id="00000000-0000-0000-0000-000000000002",
        tenant_id="00000000-0000-0000-0000-000000000001",
        email="admin@example.com",
        role="admin",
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
async def redis_client():
    """Create Redis client for testing."""
    import redis.asyncio as redis

    # Use separate database for tests
    test_redis_url = os.environ.get("TEST_REDIS_URL", "redis://localhost:6379/15")
    client = redis.Redis.from_url(test_redis_url, decode_responses=True)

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
    os.environ["BFF_RATE_LIMIT_REDIS_URL"] = os.environ.get("TEST_REDIS_URL", "redis://localhost:6379/15")
    os.environ["BFF_RATE_LIMIT_PER_IP"] = "5"
    os.environ["BFF_RATE_LIMIT_PER_USER"] = "100"
    os.environ["BFF_RATE_LIMIT_PER_TENANT"] = "1000"

    # Create new app with rate limiting enabled
    from bff_service.main import create_app

    app = create_app()

    yield app

    # Clean up rate limit keys
    await redis_client.flushdb()

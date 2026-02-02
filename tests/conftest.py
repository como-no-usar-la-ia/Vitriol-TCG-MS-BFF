"""Pytest configuration and fixtures for BFF Service tests."""

from collections.abc import AsyncGenerator, Generator
import os

import pytest
from fastapi.testclient import TestClient
from httpx import AsyncClient

# Set testing flag before any imports
os.environ["TESTING"] = "true"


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

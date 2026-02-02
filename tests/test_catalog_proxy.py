"""Tests for catalog proxy routes."""

from collections.abc import Generator
from unittest.mock import AsyncMock, MagicMock, patch
import uuid

import pytest
from fastapi.testclient import TestClient

from bff_service.main import create_app
from bff_service.api.dependencies import CurrentUser, get_current_user


@pytest.fixture
def test_app() -> Generator:
    """Create test app."""
    app = create_app()
    yield app


@pytest.fixture
def mock_user() -> CurrentUser:
    """Create mock authenticated user."""
    return CurrentUser(
        tenant_id=str(uuid.UUID("00000000-0000-0000-0000-000000000001")),
        user_id=str(uuid.UUID("00000000-0000-0000-0000-000000000002")),
        email="test@example.com",
        role="user",
    )


@pytest.fixture
def client(test_app, mock_user) -> Generator[TestClient, None, None]:
    """Create test client with auth bypass."""
    async def override_get_current_user():
        return mock_user

    test_app.dependency_overrides[get_current_user] = override_get_current_user

    with TestClient(test_app) as tc:
        yield tc

    test_app.dependency_overrides.clear()


class TestCatalogProxyRoutes:
    """Test catalog proxy routes."""

    # ========================================================================
    # Search Cards
    # ========================================================================

    @pytest.mark.asyncio
    async def test_search_cards_success(self, client: TestClient) -> None:
        """Test successful card search."""
        mock_response = [
            {
                "id": "card-1",
                "canonical_name": "Lightning Bolt",
                "set_code": "lea",
                "collector_number": "235",
                "rarity": "common",
            }
        ]

        with patch(
            "bff_service.services.catalog_client.CatalogServiceClient.search_cards",
            new=AsyncMock(return_value=mock_response),
        ):
            response = client.get("/api/v1/catalog/cards?name=Lightning+Bolt&limit=10")

            assert response.status_code == 200
            data = response.json()
            assert len(data) == 1
            assert data[0]["canonical_name"] == "Lightning Bolt"

    @pytest.mark.asyncio
    async def test_search_cards_with_filters(self, client: TestClient) -> None:
        """Test card search with set filter."""
        with patch(
            "bff_service.services.catalog_client.CatalogServiceClient.search_cards",
            new=AsyncMock(return_value=[]),
        ):
            response = client.get("/api/v1/catalog/cards?name=Lightning&set_code=lea")

            assert response.status_code == 200

    # ========================================================================
    # Resolve Card
    # ========================================================================

    @pytest.mark.asyncio
    async def test_resolve_card_success(self, client: TestClient) -> None:
        """Test successful card resolution."""
        mock_response = {
            "found": True,
            "candidates": [
                {
                    "id": "card-1",
                    "canonical_name": "Lightning Bolt",
                }
            ],
        }

        with patch(
            "bff_service.services.catalog_client.CatalogServiceClient.resolve_card",
            new=AsyncMock(return_value=mock_response),
        ):
            # With user first in parameter order, raw_text is sent in body
            response = client.post(
                "/api/v1/catalog/resolve",
                json={"raw_text": "Lightning Bolt"},
            )

            assert response.status_code == 200
            data = response.json()
            assert data["found"] is True

    # ========================================================================
    # Health Check
    # ========================================================================

    @pytest.mark.asyncio
    async def test_catalog_health_check(self, client: TestClient) -> None:
        """Test catalog service health check."""
        with patch(
            "bff_service.services.catalog_client.CatalogServiceClient.health_check",
            new=AsyncMock(return_value={"status": "healthy"}),
        ):
            response = client.get("/api/v1/catalog/health")

            assert response.status_code == 200
            data = response.json()
            assert data["status"] == "healthy"


__all__ = ["TestCatalogProxyRoutes"]

"""Tests for Search proxy routes."""

from uuid import UUID, uuid4
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from bff_service.api.dependencies import CurrentUser
from bff_service.api.routes.search import router as search_router


# ================================================================================
# Fixtures
# ================================================================================


@pytest.fixture
def mock_user() -> CurrentUser:
    """Create a mock authenticated user."""
    return CurrentUser(
        user_id=UUID("00000000-0000-0000-0000-000000000001"),
        tenant_id=UUID("00000000-0000-0000-0000-000000000001"),
        email="test@example.com",
        role="user",
    )


@pytest.fixture
def app_with_auth(mock_user: CurrentUser) -> FastAPI:
    """Create test app with search routes and auth."""
    from fastapi import Depends
    from bff_service.api.dependencies import get_current_user

    app = FastAPI()

    # Mock auth dependency
    async def mock_get_current_user():
        return mock_user

    app.dependency_overrides[get_current_user] = mock_get_current_user
    app.include_router(search_router, prefix="/api/v1")

    return app


# ================================================================================
# POST /search Endpoint Tests
# ================================================================================


class TestSearchEndpoint:
    """Tests for POST /api/v1/search endpoint."""

    @pytest.mark.asyncio
    async def test_search_success(self, app_with_auth: FastAPI) -> None:
        """Test successful catalog search."""
        from bff_service.services.search_client import SearchServiceClient

        mock_response = {
            "items": [
                {
                    "id": str(uuid4()),
                    "name": "Lightning Bolt",
                    "set_name": "Limited Edition Alpha",
                    "type_line": "Instant",
                }
            ],
            "total": 1,
            "page": 1,
            "limit": 50,
            "has_next": False,
            "query": "Lightning Bolt",
        }

        with patch("bff_service.api.routes.search.SearchServiceClient") as MockClient:
            mock_client = MagicMock()
            mock_client.search = AsyncMock(return_value=mock_response)
            mock_client.close = AsyncMock()
            MockClient.return_value = mock_client

            client = TestClient(app_with_auth)
            response = client.post(
                "/api/v1/search",
                json={"query": "Lightning Bolt"},
            )

            assert response.status_code == 200
            data = response.json()
            assert data["total"] == 1
            assert data["items"][0]["name"] == "Lightning Bolt"

    @pytest.mark.asyncio
    async def test_search_with_filters(self, app_with_auth: FastAPI) -> None:
        """Test search with filters."""
        from bff_service.services.search_client import SearchServiceClient

        mock_response = {
            "items": [],
            "total": 0,
            "page": 1,
            "limit": 50,
            "has_next": False,
            "query": "Bolt",
        }

        with patch("bff_service.api.routes.search.SearchServiceClient") as MockClient:
            mock_client = MagicMock()
            mock_client.search = AsyncMock(return_value=mock_response)
            mock_client.close = AsyncMock()
            MockClient.return_value = mock_client

            client = TestClient(app_with_auth)
            response = client.post(
                "/api/v1/search",
                json={
                    "query": "Bolt",
                    "set_code": "lea",
                    "rarity": "common",
                    "colors": ["R"],
                    "page": 2,
                    "limit": 20,
                },
            )

            assert response.status_code == 200
            mock_client.search.assert_called_once()
            call_kwargs = mock_client.search.call_args.kwargs
            assert call_kwargs["query"] == "Bolt"
            assert call_kwargs["set_code"] == "lea"
            assert call_kwargs["rarity"] == "common"
            assert call_kwargs["colors"] == ["R"]

    @pytest.mark.asyncio
    async def test_search_validation_error(self, app_with_auth: FastAPI) -> None:
        """Test search with invalid query."""
        client = TestClient(app_with_auth)
        response = client.post(
            "/api/v1/search",
            json={"query": ""},  # Empty query should fail validation
        )

        assert response.status_code == 422


# ================================================================================
# GET /search Endpoint Tests
# ================================================================================


class TestSearchGetEndpoint:
    """Tests for GET /api/v1/search endpoint."""

    @pytest.mark.asyncio
    async def test_search_get_success(self, app_with_auth: FastAPI) -> None:
        """Test successful catalog search via GET."""
        from bff_service.services.search_client import SearchServiceClient

        mock_response = {
            "items": [
                {
                    "id": str(uuid4()),
                    "name": "Lightning Bolt",
                }
            ],
            "total": 1,
            "page": 1,
            "limit": 50,
            "has_next": False,
            "query": "Lightning",
        }

        with patch("bff_service.api.routes.search.SearchServiceClient") as MockClient:
            mock_client = MagicMock()
            mock_client.search = AsyncMock(return_value=mock_response)
            mock_client.close = AsyncMock()
            MockClient.return_value = mock_client

            client = TestClient(app_with_auth)
            response = client.get("/api/v1/search?q=Lightning")

            assert response.status_code == 200
            data = response.json()
            assert data["total"] == 1

    @pytest.mark.asyncio
    async def test_search_get_with_colors(self, app_with_auth: FastAPI) -> None:
        """Test search GET with colors parameter."""
        from bff_service.services.search_client import SearchServiceClient

        mock_response = {
            "items": [],
            "total": 0,
            "page": 1,
            "limit": 50,
            "has_next": False,
            "query": "test",
        }

        with patch("bff_service.api.routes.search.SearchServiceClient") as MockClient:
            mock_client = MagicMock()
            mock_client.search = AsyncMock(return_value=mock_response)
            mock_client.close = AsyncMock()
            MockClient.return_value = mock_client

            client = TestClient(app_with_auth)
            response = client.get("/api/v1/search?q=test&colors=U,B")

            assert response.status_code == 200
            call_kwargs = mock_client.search.call_args.kwargs
            assert call_kwargs["colors"] == ["U", "B"]


# ================================================================================
# POST /search/suggest Endpoint Tests
# ================================================================================


class TestSuggestEndpoint:
    """Tests for POST /api/v1/search/suggest endpoint."""

    @pytest.mark.asyncio
    async def test_suggest_success(self, app_with_auth: FastAPI) -> None:
        """Test successful autocomplete suggestions."""
        from bff_service.services.search_client import SearchServiceClient

        mock_response = {
            "items": [
                {
                    "id": str(uuid4()),
                    "name": "Lightning Bolt",
                    "set_name": "Limited Edition Alpha",
                    "image_uri": "https://cards.scryfall.io/large/...",
                }
            ],
            "query": "Light",
        }

        with patch("bff_service.api.routes.search.SearchServiceClient") as MockClient:
            mock_client = MagicMock()
            mock_client.suggest = AsyncMock(return_value=mock_response)
            mock_client.close = AsyncMock()
            MockClient.return_value = mock_client

            client = TestClient(app_with_auth)
            response = client.post(
                "/api/v1/search/suggest",
                json={"query": "Light"},
            )

            assert response.status_code == 200
            data = response.json()
            assert len(data["items"]) == 1


# ================================================================================
# GET /search/item/{item_id} Endpoint Tests
# ================================================================================


class TestGetItemEndpoint:
    """Tests for GET /api/v1/search/item/{item_id} endpoint."""

    @pytest.mark.asyncio
    async def test_get_item_success(self, app_with_auth: FastAPI) -> None:
        """Test getting catalog item by ID."""
        from bff_service.services.search_client import SearchServiceClient

        item_id = uuid4()
        mock_response = {
            "id": str(item_id),
            "name": "Lightning Bolt",
            "set_name": "Limited Edition Alpha",
        }

        with patch("bff_service.api.routes.search.SearchServiceClient") as MockClient:
            mock_client = MagicMock()
            mock_client.get_item = AsyncMock(return_value=mock_response)
            mock_client.close = AsyncMock()
            MockClient.return_value = mock_client

            client = TestClient(app_with_auth)
            response = client.get(f"/api/v1/search/item/{item_id}")

            assert response.status_code == 200
            data = response.json()
            assert data["name"] == "Lightning Bolt"

    @pytest.mark.asyncio
    async def test_get_item_not_found(self, app_with_auth: FastAPI) -> None:
        """Test getting non-existent item returns 404."""
        from bff_service.services.search_client import SearchServiceClient

        with patch("bff_service.api.routes.search.SearchServiceClient") as MockClient:
            mock_client = MagicMock()
            mock_client.get_item = AsyncMock(return_value=None)
            mock_client.close = AsyncMock()
            MockClient.return_value = mock_client

            client = TestClient(app_with_auth)
            response = client.get(f"/api/v1/search/item/{uuid4()}")

            assert response.status_code == 404


# ================================================================================
# GET /search/sets Endpoint Tests
# ================================================================================


class TestGetSetsEndpoint:
    """Tests for GET /api/v1/search/sets endpoint."""

    @pytest.mark.asyncio
    async def test_get_sets_success(self, app_with_auth: FastAPI) -> None:
        """Test getting all card sets."""
        from bff_service.services.search_client import SearchServiceClient

        mock_response = {
            "sets": [
                {
                    "set_id": "lea",
                    "card_count": 295,
                }
            ]
        }

        with patch("bff_service.api.routes.search.SearchServiceClient") as MockClient:
            mock_client = MagicMock()
            mock_client.get_sets = AsyncMock(return_value=mock_response)
            mock_client.close = AsyncMock()
            MockClient.return_value = mock_client

            client = TestClient(app_with_auth)
            response = client.get("/api/v1/search/sets")

            assert response.status_code == 200
            # BFF returns the response as-is from Search Service
            assert response.json() == mock_response


# ================================================================================
# GET /search/rarities Endpoint Tests
# ================================================================================


class TestGetRaritiesEndpoint:
    """Tests for GET /api/v1/search/rarities endpoint."""

    @pytest.mark.asyncio
    async def test_get_rarities_success(self, app_with_auth: FastAPI) -> None:
        """Test getting all rarities."""
        from bff_service.services.search_client import SearchServiceClient

        mock_response = {
            "rarities": ["common", "uncommon", "rare", "mythic"]
        }

        with patch("bff_service.api.routes.search.SearchServiceClient") as MockClient:
            mock_client = MagicMock()
            mock_client.get_rarities = AsyncMock(return_value=mock_response)
            mock_client.close = AsyncMock()
            MockClient.return_value = mock_client

            client = TestClient(app_with_auth)
            response = client.get("/api/v1/search/rarities")

            assert response.status_code == 200
            # BFF returns the response as-is from Search Service
            assert response.json() == mock_response


# ================================================================================
# GET /search/types Endpoint Tests
# ================================================================================


class TestGetTypesEndpoint:
    """Tests for GET /api/v1/search/types endpoint."""

    @pytest.mark.asyncio
    async def test_get_types_success(self, app_with_auth: FastAPI) -> None:
        """Test getting all card types."""
        from bff_service.services.search_client import SearchServiceClient

        mock_response = {
            "types": ["Creature", "Instant", "Sorcery", "Artifact"]
        }

        with patch("bff_service.api.routes.search.SearchServiceClient") as MockClient:
            mock_client = MagicMock()
            mock_client.get_types = AsyncMock(return_value=mock_response)
            mock_client.close = AsyncMock()
            MockClient.return_value = mock_client

            client = TestClient(app_with_auth)
            response = client.get("/api/v1/search/types")

            assert response.status_code == 200
            # BFF returns the response as-is from Search Service
            assert response.json() == mock_response


# ================================================================================
# GET /search/health Endpoint Tests
# ================================================================================


class TestSearchHealthEndpoint:
    """Tests for GET /api/v1/search/health endpoint."""

    @pytest.mark.asyncio
    async def test_search_health_success(self, app_with_auth: FastAPI) -> None:
        """Test search service health check."""
        from bff_service.services.search_client import SearchServiceClient

        mock_response = {
            "status": "healthy",
            "service": "search-service",
            "version": "0.1.0",
        }

        with patch("bff_service.api.routes.search.SearchServiceClient") as MockClient:
            mock_client = MagicMock()
            mock_client.health_check = AsyncMock(return_value=mock_response)
            mock_client.close = AsyncMock()
            MockClient.return_value = mock_client

            client = TestClient(app_with_auth)
            response = client.get("/api/v1/search/health")

            assert response.status_code == 200
            data = response.json()
            assert data["status"] == "healthy"


# ================================================================================
# POST /search/hybrid Endpoint Tests
# ================================================================================


class TestHybridSearchEndpoint:
    """Tests for POST /api/v1/search/hybrid endpoint."""

    @pytest.mark.asyncio
    async def test_hybrid_search_success(self, app_with_auth: FastAPI) -> None:
        """Test successful hybrid search combining full-text and semantic."""
        fulltext_response = {
            "items": [
                {
                    "id": str(uuid4()),
                    "canonical_name": "Lightning Bolt",
                    "set_code": "LEA",
                    "collector_number": "161",
                    "rarity": "common",
                    "type_line": "Instant",
                    "score": 95,
                }
            ],
            "total": 1,
        }

        semantic_response = {
            "items": [
                {
                    "id": str(uuid4()),
                    "canonical_name": "Lightning Bolt",
                    "set_code": "LEA",
                    "similarity": 0.92,
                    "type_line": "Instant",
                }
            ],
        }

        with patch("bff_service.api.routes.search.SearchServiceClient") as MockSearchClient, \
             patch("bff_service.api.routes.search.VectorServiceClient") as MockVectorClient:
            mock_search = MagicMock()
            mock_search.search = AsyncMock(return_value=fulltext_response)
            mock_search.close = AsyncMock()
            MockSearchClient.return_value = mock_search

            mock_vector = MagicMock()
            mock_vector.semantic_search = AsyncMock(return_value=semantic_response)
            mock_vector.close = AsyncMock()
            MockVectorClient.return_value = mock_vector

            client = TestClient(app_with_auth)
            response = client.post(
                "/api/v1/search/hybrid",
                json={"query": "red instant deals damage"},
            )

            assert response.status_code == 200
            data = response.json()
            assert data["query"] == "red instant deals damage"
            assert data["total"] >= 1
            assert "results" in data
            # Check that hybrid_score is present
            if data["results"]:
                assert "hybrid_score" in data["results"][0]
                assert "source" in data["results"][0]

    @pytest.mark.asyncio
    async def test_hybrid_search_custom_weights(self, app_with_auth: FastAPI) -> None:
        """Test hybrid search with custom weights."""
        fulltext_response = {"items": [], "total": 0}
        semantic_response = {"items": []}

        with patch("bff_service.api.routes.search.SearchServiceClient") as MockSearchClient, \
             patch("bff_service.api.routes.search.VectorServiceClient") as MockVectorClient:
            mock_search = MagicMock()
            mock_search.search = AsyncMock(return_value=fulltext_response)
            mock_search.close = AsyncMock()
            MockSearchClient.return_value = mock_search

            mock_vector = MagicMock()
            mock_vector.semantic_search = AsyncMock(return_value=semantic_response)
            mock_vector.close = AsyncMock()
            MockVectorClient.return_value = mock_vector

            client = TestClient(app_with_auth)
            response = client.post(
                "/api/v1/search/hybrid",
                json={
                    "query": "test",
                    "fulltext_weight": 0.8,
                    "semantic_weight": 0.2,
                },
            )

            assert response.status_code == 200
            data = response.json()
            assert data["metadata"]["fulltext_weight"] == 0.8
            assert data["metadata"]["semantic_weight"] == 0.2

    @pytest.mark.asyncio
    async def test_hybrid_search_deduplication(self, app_with_auth: FastAPI) -> None:
        """Test that results are deduplicated by canonical_name."""
        # Same card appears in both full-text and semantic results
        fulltext_response = {
            "items": [
                {
                    "id": str(uuid4()),
                    "canonical_name": "Shivan Dragon",
                    "set_code": "LEA",
                    "score": 85,
                }
            ],
            "total": 1,
        }

        semantic_response = {
            "items": [
                {
                    "id": str(uuid4()),
                    "canonical_name": "Shivan Dragon",
                    "set_code": "2XM",
                    "similarity": 0.88,
                }
            ],
        }

        with patch("bff_service.api.routes.search.SearchServiceClient") as MockSearchClient, \
             patch("bff_service.api.routes.search.VectorServiceClient") as MockVectorClient:
            mock_search = MagicMock()
            mock_search.search = AsyncMock(return_value=fulltext_response)
            mock_search.close = AsyncMock()
            MockSearchClient.return_value = mock_search

            mock_vector = MagicMock()
            mock_vector.semantic_search = AsyncMock(return_value=semantic_response)
            mock_vector.close = AsyncMock()
            MockVectorClient.return_value = mock_vector

            client = TestClient(app_with_auth)
            response = client.post(
                "/api/v1/search/hybrid",
                json={"query": "dragon"},
            )

            assert response.status_code == 200
            data = response.json()
            # Should only have ONE result (deduplicated)
            canonical_names = [r["canonical_name"] for r in data["results"]]
            assert canonical_names.count("Shivan Dragon") == 1
            # Source should be 'hybrid' since it appeared in both
            shivan_result = next(r for r in data["results"] if r["canonical_name"] == "Shivan Dragon")
            assert shivan_result["source"] == "hybrid"
            # Should have both scores
            assert shivan_result["fulltext_score"] is not None
            assert shivan_result["semantic_score"] is not None


# ================================================================================
# GET /search/hybrid Endpoint Tests
# ================================================================================


class TestHybridSearchGetEndpoint:
    """Tests for GET /api/v1/search/hybrid endpoint."""

    @pytest.mark.asyncio
    async def test_hybrid_search_get_success(self, app_with_auth: FastAPI) -> None:
        """Test hybrid search via GET."""
        fulltext_response = {
            "items": [
                {
                    "id": str(uuid4()),
                    "canonical_name": "Counterspell",
                    "set_code": "ICE",
                    "score": 90,
                }
            ],
            "total": 1,
        }

        semantic_response = {"items": []}

        with patch("bff_service.api.routes.search.SearchServiceClient") as MockSearchClient, \
             patch("bff_service.api.routes.search.VectorServiceClient") as MockVectorClient:
            mock_search = MagicMock()
            mock_search.search = AsyncMock(return_value=fulltext_response)
            mock_search.close = AsyncMock()
            MockSearchClient.return_value = mock_search

            mock_vector = MagicMock()
            mock_vector.semantic_search = AsyncMock(return_value=semantic_response)
            mock_vector.close = AsyncMock()
            MockVectorClient.return_value = mock_vector

            client = TestClient(app_with_auth)
            response = client.get("/api/v1/search/hybrid?q=counter&limit=10")

            assert response.status_code == 200
            data = response.json()
            assert data["query"] == "counter"
            assert data["metadata"]["search_type"] == "hybrid"


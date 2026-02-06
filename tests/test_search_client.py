"""Tests for Search Service client."""

from collections.abc import Generator
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest
from httpx import HTTPStatusError, RequestError, TimeoutException

from bff_service.services.search_client import SearchServiceClient
from bff_service.services.base_client import (
    BadRequestError,
    NotFoundError as ServiceNotFoundError,
    ServiceTimeoutError,
    ServiceUnavailableError,
)


@pytest.fixture
def mock_response():
    """Create a mock response."""
    response = MagicMock()
    response.status_code = 200
    response.headers = {"content-type": "application/json"}
    return response


@pytest.fixture
def search_client() -> SearchServiceClient:
    """Create a Search Service client."""
    return SearchServiceClient()


class TestSearchServiceClient:
    """Test Search Service client."""

    # ========================================================================
    # Search
    # ========================================================================

    @pytest.mark.asyncio
    async def test_search_success(
        self, search_client: SearchServiceClient
    ) -> None:
        """Test successful catalog search."""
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

        with patch.object(
            search_client, "_request", new=AsyncMock(return_value=mock_response)
        ):
            result = await search_client.search(query="Lightning Bolt")

            assert result["total"] == 1
            assert result["items"][0]["name"] == "Lightning Bolt"

    @pytest.mark.asyncio
    async def test_search_with_filters(
        self, search_client: SearchServiceClient
    ) -> None:
        """Test search with filters."""
        with patch.object(
            search_client, "_request", new=AsyncMock()
        ) as mock_request:
            mock_request.return_value = {
                "items": [],
                "total": 0,
                "page": 1,
                "limit": 50,
                "has_next": False,
                "query": "Bolt",
            }

            await search_client.search(
                query="Bolt",
                set_code="lea",
                rarity="common",
                colors=["R"],
                page=2,
                limit=20,
            )

            mock_request.assert_called_once()
            call_kwargs = mock_request.call_args.kwargs
            assert call_kwargs["json_data"]["query"] == "Bolt"
            assert call_kwargs["json_data"]["set_code"] == "lea"
            assert call_kwargs["json_data"]["rarity"] == "common"
            assert call_kwargs["json_data"]["colors"] == ["R"]
            assert call_kwargs["json_data"]["page"] == 2
            assert call_kwargs["json_data"]["limit"] == 20

    @pytest.mark.asyncio
    async def test_search_limit_cap(
        self, search_client: SearchServiceClient
    ) -> None:
        """Test that search limit is capped at 100."""
        with patch.object(
            search_client, "_request", new=AsyncMock()
        ) as mock_request:
            mock_request.return_value = {
                "items": [],
                "total": 0,
                "page": 1,
                "limit": 100,
                "has_next": False,
                "query": "test",
            }

            await search_client.search(query="test", limit=200)

            call_kwargs = mock_request.call_args.kwargs
            assert call_kwargs["json_data"]["limit"] == 100

    @pytest.mark.asyncio
    async def test_search_with_numeric_filters(
        self, search_client: SearchServiceClient
    ) -> None:
        """Test search with numeric filters (CMC, price)."""
        with patch.object(
            search_client, "_request", new=AsyncMock()
        ) as mock_request:
            mock_request.return_value = {
                "items": [],
                "total": 0,
                "page": 1,
                "limit": 50,
                "has_next": False,
                "query": "test",
            }

            await search_client.search(
                query="test",
                min_cmc=1.0,
                max_cmc=3.0,
                min_price=0.5,
                max_price=10.0,
            )

            call_kwargs = mock_request.call_args.kwargs
            assert call_kwargs["json_data"]["min_cmc"] == 1.0
            assert call_kwargs["json_data"]["max_cmc"] == 3.0
            assert call_kwargs["json_data"]["min_price"] == 0.5
            assert call_kwargs["json_data"]["max_price"] == 10.0

    # ========================================================================
    # Suggest
    # ========================================================================

    @pytest.mark.asyncio
    async def test_suggest_success(
        self, search_client: SearchServiceClient
    ) -> None:
        """Test successful autocomplete suggestions."""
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

        with patch.object(
            search_client, "_request", new=AsyncMock(return_value=mock_response)
        ):
            result = await search_client.suggest(query="Light")

            assert len(result["items"]) == 1
            assert result["items"][0]["name"] == "Lightning Bolt"

    @pytest.mark.asyncio
    async def test_suggest_with_limit(
        self, search_client: SearchServiceClient
    ) -> None:
        """Test suggestions with custom limit."""
        with patch.object(
            search_client, "_request", new=AsyncMock()
        ) as mock_request:
            mock_request.return_value = {"items": [], "query": "test"}

            await search_client.suggest(query="test", limit=25)

            call_kwargs = mock_request.call_args.kwargs
            assert call_kwargs["json_data"]["limit"] == 25

    @pytest.mark.asyncio
    async def test_suggest_limit_cap(
        self, search_client: SearchServiceClient
    ) -> None:
        """Test that suggest limit is capped at 50."""
        with patch.object(
            search_client, "_request", new=AsyncMock()
        ) as mock_request:
            mock_request.return_value = {"items": [], "query": "test"}

            await search_client.suggest(query="test", limit=100)

            call_kwargs = mock_request.call_args.kwargs
            assert call_kwargs["json_data"]["limit"] == 50

    # ========================================================================
    # Get Item
    # ========================================================================

    @pytest.mark.asyncio
    async def test_get_item_success(
        self, search_client: SearchServiceClient
    ) -> None:
        """Test getting catalog item by ID."""
        item_id = uuid4()
        item_data = {
            "id": str(item_id),
            "name": "Lightning Bolt",
            "set_name": "Limited Edition Alpha",
        }

        with patch.object(
            search_client, "_request", new=AsyncMock(return_value=item_data)
        ):
            result = await search_client.get_item(item_id)

            assert result["name"] == "Lightning Bolt"

    @pytest.mark.asyncio
    async def test_get_item_not_found(
        self, search_client: SearchServiceClient
    ) -> None:
        """Test getting non-existent item returns None."""
        with patch.object(
            search_client, "_request", new=AsyncMock(
                side_effect=ServiceNotFoundError("Item not found", "search")
            )
        ):
            result = await search_client.get_item(uuid4())

            assert result is None

    # ========================================================================
    # Get Sets
    # ========================================================================

    @pytest.mark.asyncio
    async def test_get_sets_success(
        self, search_client: SearchServiceClient
    ) -> None:
        """Test getting all card sets."""
        mock_response = {
            "sets": [
                {
                    "set_id": "lea",
                    "card_count": 295,
                }
            ]
        }

        with patch.object(
            search_client, "_request", new=AsyncMock(return_value=mock_response)
        ):
            result = await search_client.get_sets()

            assert len(result["sets"]) == 1
            assert result["sets"][0]["set_id"] == "lea"

    @pytest.mark.asyncio
    async def test_get_sets_with_game_filter(
        self, search_client: SearchServiceClient
    ) -> None:
        """Test getting sets with game filter."""
        game_id = uuid4()

        with patch.object(
            search_client, "_request", new=AsyncMock()
        ) as mock_request:
            mock_request.return_value = {"items": []}

            await search_client.get_sets(game_id=game_id)

            call_kwargs = mock_request.call_args.kwargs
            assert call_kwargs["params"]["game_id"] == str(game_id)

    # ========================================================================
    # Get Rarities
    # ========================================================================

    @pytest.mark.asyncio
    async def test_get_rarities_success(
        self, search_client: SearchServiceClient
    ) -> None:
        """Test getting all rarities."""
        mock_response = {
            "items": ["common", "uncommon", "rare", "mythic"]
        }

        with patch.object(
            search_client, "_request", new=AsyncMock(return_value=mock_response)
        ):
            result = await search_client.get_rarities()

            assert len(result["items"]) == 4
            assert "common" in result["items"]

    @pytest.mark.asyncio
    async def test_get_rarities_with_game_filter(
        self, search_client: SearchServiceClient
    ) -> None:
        """Test getting rarities with game filter."""
        game_id = uuid4()

        with patch.object(
            search_client, "_request", new=AsyncMock()
        ) as mock_request:
            mock_request.return_value = {"items": []}

            await search_client.get_rarities(game_id=game_id)

            call_kwargs = mock_request.call_args.kwargs
            assert call_kwargs["params"]["game_id"] == str(game_id)

    # ========================================================================
    # Get Types
    # ========================================================================

    @pytest.mark.asyncio
    async def test_get_types_success(
        self, search_client: SearchServiceClient
    ) -> None:
        """Test getting all card types."""
        mock_response = {
            "items": ["Creature", "Instant", "Sorcery", "Artifact"]
        }

        with patch.object(
            search_client, "_request", new=AsyncMock(return_value=mock_response)
        ):
            result = await search_client.get_types()

            assert len(result["items"]) == 4
            assert "Creature" in result["items"]

    @pytest.mark.asyncio
    async def test_get_types_with_game_filter(
        self, search_client: SearchServiceClient
    ) -> None:
        """Test getting types with game filter."""
        game_id = uuid4()

        with patch.object(
            search_client, "_request", new=AsyncMock()
        ) as mock_request:
            mock_request.return_value = {"items": []}

            await search_client.get_types(game_id=game_id)

            call_kwargs = mock_request.call_args.kwargs
            assert call_kwargs["params"]["game_id"] == str(game_id)

    # ========================================================================
    # Health Check
    # ========================================================================

    @pytest.mark.asyncio
    async def test_health_check_success(
        self, search_client: SearchServiceClient
    ) -> None:
        """Test successful health check."""
        with patch.object(
            search_client, "_request", new=AsyncMock(
                return_value={"status": "healthy", "service": "search-service"}
            )
        ):
            result = await search_client.health_check()

            assert result["status"] == "healthy"
            assert result["service"] == "search-service"

    # ========================================================================
    # Client Lifecycle
    # ========================================================================

    @pytest.mark.asyncio
    async def test_close_client(
        self, search_client: SearchServiceClient
    ) -> None:
        """Test closing the HTTP client."""
        mock_client = AsyncMock()
        search_client._client = mock_client

        await search_client.close()

        mock_client.aclose.assert_called_once()
        assert search_client._client is None

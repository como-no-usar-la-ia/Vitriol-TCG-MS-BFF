"""Tests for aggregation API routes (dashboard, search, etc.)."""

from datetime import UTC, datetime
from uuid import UUID, uuid4
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from bff_service.api.dependencies import CurrentUser
from bff_service.api.routes.aggregation import router as aggregation_router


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
def mock_admin_user() -> CurrentUser:
    """Create a mock admin user."""
    return CurrentUser(
        user_id=UUID("00000000-0000-0000-0000-000000000002"),
        tenant_id=UUID("00000000-0000-0000-0000-000000000001"),
        email="admin@example.com",
        role="admin",
    )


@pytest.fixture
def app_with_auth(mock_user: CurrentUser) -> FastAPI:
    """Create test app with aggregation routes and auth."""
    from fastapi import Depends
    from bff_service.api.dependencies import get_current_user

    app = FastAPI()

    # Mock auth dependency
    async def mock_get_current_user():
        return mock_user

    app.dependency_overrides[get_current_user] = mock_get_current_user
    app.include_router(aggregation_router, prefix="/api/v1")

    return app


# ================================================================================
# Dashboard Endpoint Tests
# ================================================================================


class TestDashboardEndpoint:
    """Tests for GET /api/v1/dashboard endpoint."""

    @pytest.mark.asyncio
    async def test_get_dashboard_success(self, app_with_auth: FastAPI) -> None:
        """Test successful dashboard data retrieval."""
        from bff_service.services.aggregation import AggregationService, AggregateDashboardData

        # Mock aggregation service
        mock_dashboard_data = AggregateDashboardData(
            stats={"total_items": 100, "total_cards": 250},
            recent_items=[
                {"id": "item1", "card_name": "Lightning Bolt", "quantity": 4}
            ],
            locations=[
                {"id": "loc1", "name": "Binder 1", "item_count": 50}
            ],
            popular_cards=[
                {"id": "card1", "name": "Lightning Bolt", "count": 10}
            ],
        )

        with patch("bff_service.api.routes.aggregation.AggregationService") as MockService:
            mock_service = MagicMock()
            mock_service.get_dashboard_data = AsyncMock(return_value=mock_dashboard_data)
            mock_service.close = AsyncMock()
            MockService.return_value = mock_service

            client = TestClient(app_with_auth)
            response = client.get("/api/v1/dashboard")

            assert response.status_code == 200
            data = response.json()
            assert "stats" in data
            assert "recent_items" in data
            assert "locations" in data
            assert "popular_cards" in data

    @pytest.mark.asyncio
    async def test_get_dashboard_custom_limits(self, app_with_auth: FastAPI) -> None:
        """Test dashboard with custom limit parameters."""
        from bff_service.services.aggregation import AggregationService, AggregateDashboardData

        mock_dashboard_data = AggregateDashboardData(
            stats={},
            recent_items=[],
            locations=[],
            popular_cards=[],
        )

        with patch("bff_service.api.routes.aggregation.AggregationService") as MockService:
            mock_service = MagicMock()
            mock_service.get_dashboard_data = AsyncMock(return_value=mock_dashboard_data)
            mock_service.close = AsyncMock()
            MockService.return_value = mock_service

            client = TestClient(app_with_auth)
            response = client.get("/api/v1/dashboard?recent_items_limit=10&popular_cards_limit=20")

            assert response.status_code == 200
            # Verify the service was called with correct parameters
            mock_service.get_dashboard_data.assert_called_once()
            call_args = mock_service.get_dashboard_data.call_args
            assert call_args.kwargs["recent_items_limit"] == 10
            assert call_args.kwargs["popular_cards_limit"] == 20

    @pytest.mark.asyncio
    async def test_get_dashboard_partial_failure(self, app_with_auth: FastAPI) -> None:
        """Test dashboard with partial service failures."""
        from bff_service.services.aggregation import AggregationService, AggregateDashboardData

        # Return partial data
        mock_dashboard_data = AggregateDashboardData(
            stats={"total_items": 100},
            recent_items=None,  # Failed to fetch
            locations=[],
            popular_cards=None,  # Failed to fetch
        )

        with patch("bff_service.api.routes.aggregation.AggregationService") as MockService:
            mock_service = MagicMock()
            mock_service.get_dashboard_data = AsyncMock(return_value=mock_dashboard_data)
            mock_service.close = AsyncMock()
            MockService.return_value = mock_service

            client = TestClient(app_with_auth)
            response = client.get("/api/v1/dashboard")

            # Should still return 200 with partial data
            assert response.status_code == 200
            data = response.json()
            assert data["stats"] == {"total_items": 100}


# ================================================================================
# Card with Inventory Endpoint Tests
# ================================================================================


class TestCardWithInventoryEndpoint:
    """Tests for GET /api/v1/cards/{card_id} endpoint."""

    @pytest.mark.asyncio
    async def test_get_card_with_inventory_success(self, app_with_auth: FastAPI) -> None:
        """Test successful card with inventory retrieval."""
        from bff_service.services.aggregation import AggregationService, CardWithInventory

        mock_result = CardWithInventory(
            card={"id": "card1", "name": "Lightning Bolt", "mana_cost": "{R}"},
            inventory_items=[
                {"id": "item1", "quantity": 4, "condition": "near_mint"}
            ],
            total_quantity=4,
            locations=[
                {"id": "loc1", "name": "Binder 1"}
            ],
        )

        with patch("bff_service.api.routes.aggregation.AggregationService") as MockService:
            mock_service = MagicMock()
            mock_service.get_card_with_inventory = AsyncMock(return_value=mock_result)
            mock_service.close = AsyncMock()
            MockService.return_value = mock_service

            client = TestClient(app_with_auth)
            response = client.get("/api/v1/cards/card1")

            assert response.status_code == 200
            data = response.json()
            assert data["card"]["id"] == "card1"
            assert data["total_quantity"] == 4
            assert len(data["inventory"]) == 1

    @pytest.mark.asyncio
    async def test_get_card_with_inventory_not_found(self, app_with_auth: FastAPI) -> None:
        """Test card with inventory when card not found."""
        from bff_service.services.aggregation import AggregationService, CardWithInventory

        # Service returns empty CardWithInventory when card not found
        mock_result = CardWithInventory(
            card=None,
            inventory_items=[],
            total_quantity=0,
            locations=[],
        )

        with patch("bff_service.api.routes.aggregation.AggregationService") as MockService:
            mock_service = MagicMock()
            mock_service.get_card_with_inventory = AsyncMock(return_value=mock_result)
            mock_service.close = AsyncMock()
            MockService.return_value = mock_service

            client = TestClient(app_with_auth)
            response = client.get("/api/v1/cards/nonexistent")

            # Should return 200 with empty result
            assert response.status_code == 200
            data = response.json()
            assert data["card"] is None
            assert data["total_quantity"] == 0

    @pytest.mark.asyncio
    async def test_get_card_with_inventory_no_inventory(self, app_with_auth: FastAPI) -> None:
        """Test card with inventory when user has no inventory."""
        from bff_service.services.aggregation import AggregationService, CardWithInventory

        mock_result = CardWithInventory(
            card={"id": "card1", "name": "Lightning Bolt"},
            inventory_items=[],
            total_quantity=0,
            locations=[],
        )

        with patch("bff_service.api.routes.aggregation.AggregationService") as MockService:
            mock_service = MagicMock()
            mock_service.get_card_with_inventory = AsyncMock(return_value=mock_result)
            mock_service.close = AsyncMock()
            MockService.return_value = mock_service

            client = TestClient(app_with_auth)
            response = client.get("/api/v1/cards/card1")

            assert response.status_code == 200
            data = response.json()
            assert data["total_quantity"] == 0
            assert data["inventory"] == []


# ================================================================================
# Search with Inventory Endpoint Tests
# ================================================================================


class TestSearchWithInventoryEndpoint:
    """Tests for GET /api/v1/search endpoint."""

    @pytest.mark.asyncio
    async def test_search_with_inventory_success(self, app_with_auth: FastAPI) -> None:
        """Test successful search with inventory."""
        from bff_service.services.aggregation import AggregationService, SearchResultWithInventory

        mock_results = [
            SearchResultWithInventory(
                catalog_card={"id": "card1", "name": "Lightning Bolt"},
                inventory_items=[
                    {"id": "item1", "quantity": 4, "condition": "near_mint"}
                ],
                total_in_inventory=4,
            )
        ]

        with patch("bff_service.api.routes.aggregation.AggregationService") as MockService:
            mock_service = MagicMock()
            mock_service.search_with_inventory = AsyncMock(return_value=mock_results)
            mock_service.close = AsyncMock()
            MockService.return_value = mock_service

            client = TestClient(app_with_auth)
            response = client.get("/api/v1/search?q=Lightning")

            assert response.status_code == 200
            data = response.json()
            assert "results" in data
            assert len(data["results"]) == 1
            assert data["total_catalog"] == 1
            assert data["total_in_inventory"] == 4

    @pytest.mark.asyncio
    async def test_search_with_inventory_no_results(self, app_with_auth: FastAPI) -> None:
        """Test search with inventory when no results found."""
        from bff_service.services.aggregation import AggregationService

        with patch("bff_service.api.routes.aggregation.AggregationService") as MockService:
            mock_service = MagicMock()
            mock_service.search_with_inventory = AsyncMock(return_value=[])
            mock_service.close = AsyncMock()
            MockService.return_value = mock_service

            client = TestClient(app_with_auth)
            response = client.get("/api/v1/search?q=NonexistentCard")

            assert response.status_code == 200
            data = response.json()
            assert data["results"] == []
            assert data["total_catalog"] == 0
            assert data["total_in_inventory"] == 0

    @pytest.mark.asyncio
    async def test_search_with_inventory_custom_limit(self, app_with_auth: FastAPI) -> None:
        """Test search with custom limit parameter."""
        from bff_service.services.aggregation import AggregationService, SearchResultWithInventory

        mock_results = [
            SearchResultWithInventory(
                catalog_card={"id": f"card{i}", "name": f"Card {i}"},
                inventory_items=[],
                total_in_inventory=0,
            )
            for i in range(25)
        ]

        with patch("bff_service.api.routes.aggregation.AggregationService") as MockService:
            mock_service = MagicMock()
            mock_service.search_with_inventory = AsyncMock(return_value=mock_results)
            mock_service.close = AsyncMock()
            MockService.return_value = mock_service

            client = TestClient(app_with_auth)
            response = client.get("/api/v1/search?q=Test&limit=25")

            assert response.status_code == 200
            # Verify service was called with correct limit
            mock_service.search_with_inventory.assert_called_once()
            call_args = mock_service.search_with_inventory.call_args
            assert call_args.kwargs["limit"] == 25

    @pytest.mark.asyncio
    async def test_search_with_inventory_missing_query(self, app_with_auth: FastAPI) -> None:
        """Test search validation when query parameter is missing."""
        client = TestClient(app_with_auth)
        response = client.get("/api/v1/search")

        # Should return 422 validation error
        assert response.status_code == 422


# ================================================================================
# Collection Analysis Endpoint Tests
# ================================================================================


class TestAnalyzeCollectionEndpoint:
    """Tests for POST /api/v1/collection/analyze endpoint."""

    @pytest.mark.asyncio
    async def test_analyze_collection_success(self, app_with_auth: FastAPI) -> None:
        """Test successful collection analysis."""
        from bff_service.services.aggregation import AggregationService

        mock_analysis = {
            "cards": [
                {
                    "name": "Lightning Bolt",
                    "catalog": {"id": "card1", "name": "Lightning Bolt"},
                    "inventory": {"quantity": 4},
                    "price": {"usd": 2.50},
                }
            ],
            "summary": {
                "total_cards": 4,
                "total_unique": 1,
                "estimated_value_usd": 10.0,
            },
        }

        with patch("bff_service.api.routes.aggregation.AggregationService") as MockService:
            mock_service = MagicMock()
            mock_service.analyze_collection = AsyncMock(return_value=mock_analysis)
            mock_service.close = AsyncMock()
            MockService.return_value = mock_service

            client = TestClient(app_with_auth)
            response = client.post(
                "/api/v1/collection/analyze",
                json={"card_names": ["Lightning Bolt", "Black Lotus"]}
            )

            assert response.status_code == 200
            data = response.json()
            assert "cards" in data
            assert "summary" in data
            assert data["summary"]["total_unique"] == 1

    @pytest.mark.asyncio
    async def test_analyze_collection_empty_list(self, app_with_auth: FastAPI) -> None:
        """Test collection analysis with empty card list."""
        from bff_service.services.aggregation import AggregationService

        mock_analysis = {
            "cards": [],
            "summary": {"total_cards": 0, "total_unique": 0, "estimated_value_usd": 0.0},
        }

        with patch("bff_service.api.routes.aggregation.AggregationService") as MockService:
            mock_service = MagicMock()
            mock_service.analyze_collection = AsyncMock(return_value=mock_analysis)
            mock_service.close = AsyncMock()
            MockService.return_value = mock_service

            client = TestClient(app_with_auth)
            response = client.post(
                "/api/v1/collection/analyze",
                json={"card_names": []}
            )

            # Should return 422 validation error (empty list not allowed by schema)
            # or 200 if service handles it
            assert response.status_code in [200, 422]

    @pytest.mark.asyncio
    async def test_analyze_collection_card_not_found(self, app_with_auth: FastAPI) -> None:
        """Test collection analysis when some cards not found."""
        from bff_service.services.aggregation import AggregationService

        mock_analysis = {
            "cards": [
                {
                    "name": "NonexistentCard",
                    "catalog": None,
                    "inventory": None,
                    "price": None,
                }
            ],
            "summary": {"total_cards": 0, "total_unique": 0, "estimated_value_usd": 0.0},
        }

        with patch("bff_service.api.routes.aggregation.AggregationService") as MockService:
            mock_service = MagicMock()
            mock_service.analyze_collection = AsyncMock(return_value=mock_analysis)
            mock_service.close = AsyncMock()
            MockService.return_value = mock_service

            client = TestClient(app_with_auth)
            response = client.post(
                "/api/v1/collection/analyze",
                json={"card_names": ["NonexistentCard"]}
            )

            assert response.status_code == 200
            data = response.json()
            assert data["cards"][0]["catalog"] is None

    @pytest.mark.asyncio
    async def test_analyze_collection_max_cards(self, app_with_auth: FastAPI) -> None:
        """Test collection analysis with maximum allowed cards."""
        from bff_service.services.aggregation import AggregationService

        mock_analysis = {
            "cards": [{"name": f"Card {i}", "catalog": None, "inventory": None, "price": None}
                      for i in range(50)],
            "summary": {"total_cards": 0, "total_unique": 0, "estimated_value_usd": 0.0},
        }

        with patch("bff_service.api.routes.aggregation.AggregationService") as MockService:
            mock_service = MagicMock()
            mock_service.analyze_collection = AsyncMock(return_value=mock_analysis)
            mock_service.close = AsyncMock()
            MockService.return_value = mock_service

            client = TestClient(app_with_auth)
            card_names = [f"Card {i}" for i in range(50)]
            response = client.post(
                "/api/v1/collection/analyze",
                json={"card_names": card_names}
            )

            assert response.status_code == 200

    @pytest.mark.asyncio
    async def test_analyze_collection_too_many_cards(self, app_with_auth: FastAPI) -> None:
        """Test collection analysis validation when too many cards."""
        client = TestClient(app_with_auth)
        # Schema max_length is 50, so 51 should fail validation
        card_names = [f"Card {i}" for i in range(51)]
        response = client.post(
            "/api/v1/collection/analyze",
            json={"card_names": card_names}
        )

        # Should return 422 validation error
        assert response.status_code == 422


# ================================================================================
# Response Schema Tests
# ================================================================================


class TestResponseSchemas:
    """Tests for Pydantic response schemas."""

    def test_dashboard_response_schema(self) -> None:
        """Test DashboardResponse schema validation."""
        from bff_service.api.routes.aggregation import DashboardResponse

        response = DashboardResponse(
            stats={"total": 100},
            recent_items=[{"id": "1"}],
            locations=[{"id": "1"}],
            popular_cards=[{"id": "1"}],
        )

        assert response.stats == {"total": 100}
        assert response.recent_items == [{"id": "1"}]

    def test_card_with_inventory_response_schema(self) -> None:
        """Test CardWithInventoryResponse schema validation."""
        from bff_service.api.routes.aggregation import CardWithInventoryResponse

        response = CardWithInventoryResponse(
            card={"id": "1", "name": "Test"},
            inventory=[],
            total_quantity=0,
            locations=[],
        )

        assert response.card is not None
        assert response.total_quantity == 0

    def test_search_with_inventory_response_schema(self) -> None:
        """Test SearchWithInventoryResponse schema validation."""
        from bff_service.api.routes.aggregation import SearchWithInventoryResponse

        response = SearchWithInventoryResponse(
            results=[],
            total_catalog=0,
            total_in_inventory=0,
        )

        assert response.results == []
        assert response.total_catalog == 0

    def test_analyzed_card_schema(self) -> None:
        """Test AnalyzedCard schema validation."""
        from bff_service.api.routes.aggregation import AnalyzedCard

        card = AnalyzedCard(
            name="Lightning Bolt",
            catalog={"id": "1"},
            inventory={"quantity": 4},
            price={"usd": 2.50},
        )

        assert card.name == "Lightning Bolt"
        assert card.catalog is not None

    def test_analysis_summary_schema(self) -> None:
        """Test AnalysisSummary schema validation."""
        from bff_service.api.routes.aggregation import AnalysisSummary

        summary = AnalysisSummary(
            total_cards=100,
            total_unique=50,
            estimated_value_usd=250.0,
        )

        assert summary.total_cards == 100
        assert summary.estimated_value_usd == 250.0

    def test_analyze_collection_response_schema(self) -> None:
        """Test AnalyzeCollectionResponse schema validation."""
        from bff_service.api.routes.aggregation import AnalyzeCollectionResponse, AnalyzedCard, AnalysisSummary

        response = AnalyzeCollectionResponse(
            cards=[
                AnalyzedCard(
                    name="Lightning Bolt",
                    catalog={"id": "1"},
                    inventory={"quantity": 4},
                    price={"usd": 2.50},
                )
            ],
            summary=AnalysisSummary(
                total_cards=4,
                total_unique=1,
                estimated_value_usd=10.0,
            ),
        )

        assert len(response.cards) == 1
        assert response.summary.total_unique == 1

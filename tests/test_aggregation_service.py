"""Tests for Aggregation service."""

import asyncio
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from bff_service.services.aggregation import (
    AggregateDashboardData,
    AggregationResult,
    AggregationService,
    CardWithInventory,
    SearchResultWithInventory,
)


class TestAggregationResult:
    """Tests for AggregationResult dataclass."""

    def test_aggregation_result_success(self) -> None:
        """Test successful aggregation result."""
        result = AggregationResult(
            success=True,
            data={"key": "value"},
            duration_ms=100.0,
        )

        assert result.success is True
        assert result.data == {"key": "value"}
        assert result.duration_ms == 100.0
        assert result.error is None

    def test_aggregation_result_failure(self) -> None:
        """Test failed aggregation result."""
        result = AggregationResult(
            success=False,
            error="Service unavailable",
            duration_ms=5000.0,
        )

        assert result.success is False
        assert result.error == "Service unavailable"
        assert result.data is None

    def test_aggregation_result_success_with_defaults(self) -> None:
        """Test aggregation result with success and default optional values."""
        result = AggregationResult(success=True)

        assert result.success is True
        assert result.data is None
        assert result.error is None
        assert result.duration_ms == 0.0

    def test_aggregation_result_failure_with_defaults(self) -> None:
        """Test aggregation result with failure and default optional values."""
        result = AggregationResult(success=False, error="Failed")

        assert result.success is False
        assert result.error == "Failed"
        assert result.data is None
        assert result.duration_ms == 0.0


class TestCardWithInventory:
    """Tests for CardWithInventory dataclass."""

    def test_card_with_inventory_defaults(self) -> None:
        """Test default values."""
        card = CardWithInventory()

        assert card.card is None
        assert card.inventory_items == []
        assert card.total_quantity == 0
        assert card.locations == []

    def test_card_with_inventory_with_data(self) -> None:
        """Test card with inventory data."""
        card = CardWithInventory(
            card={"id": "abc", "name": "Lightning Bolt"},
            inventory_items=[{"id": "1"}],
            total_quantity=3,
            locations=[{"id": "loc1"}],
        )

        assert card.card == {"id": "abc", "name": "Lightning Bolt"}
        assert card.inventory_items == [{"id": "1"}]
        assert card.total_quantity == 3
        assert card.locations == [{"id": "loc1"}]

    def test_to_dict(self) -> None:
        """Test to_dict method."""
        card = CardWithInventory(
            card={"id": "abc"},
            inventory_items=[{"id": "1"}],
            total_quantity=2,
            locations=[{"id": "loc1"}],
        )

        result = card.to_dict()

        assert result == {
            "card": {"id": "abc"},
            "inventory": [{"id": "1"}],
            "total_quantity": 2,
            "locations": [{"id": "loc1"}],
        }


class TestSearchResultWithInventory:
    """Tests for SearchResultWithInventory dataclass."""

    def test_defaults(self) -> None:
        """Test default values."""
        result = SearchResultWithInventory()

        assert result.catalog_card is None
        assert result.inventory_items == []
        assert result.total_in_inventory == 0

    def test_with_data(self) -> None:
        """Test with data."""
        result = SearchResultWithInventory(
            catalog_card={"id": "abc"},
            inventory_items=[{"id": "1"}],
            total_in_inventory=5,
        )

        assert result.catalog_card == {"id": "abc"}
        assert result.inventory_items == [{"id": "1"}]
        assert result.total_in_inventory == 5

    def test_to_dict(self) -> None:
        """Test to_dict method."""
        result = SearchResultWithInventory(
            catalog_card={"id": "xyz"},
            inventory_items=[],
            total_in_inventory=0,
        )

        result_dict = result.to_dict()

        assert result_dict == {
            "card": {"id": "xyz"},
            "inventory": [],
            "total_in_inventory": 0,
        }


class TestAggregateDashboardData:
    """Tests for AggregateDashboardData dataclass."""

    def test_defaults(self) -> None:
        """Test default values."""
        dashboard = AggregateDashboardData()

        assert dashboard.stats is None
        assert dashboard.recent_items is None
        assert dashboard.locations is None
        assert dashboard.popular_cards is None
        assert dashboard.stats_duration_ms == 0.0
        assert dashboard.items_duration_ms == 0.0
        assert dashboard.locations_duration_ms == 0.0
        assert dashboard.cards_duration_ms == 0.0

    def test_with_data(self) -> None:
        """Test with data."""
        dashboard = AggregateDashboardData(
            stats={"total_cards": 100},
            recent_items=[{"id": "1"}],
            locations=[{"id": "loc1"}],
            popular_cards=[{"id": "card1"}],
            stats_duration_ms=50.0,
            items_duration_ms=100.0,
            locations_duration_ms=75.0,
            cards_duration_ms=60.0,
        )

        assert dashboard.stats == {"total_cards": 100}
        assert dashboard.recent_items == [{"id": "1"}]
        assert dashboard.locations == [{"id": "loc1"}]
        assert dashboard.popular_cards == [{"id": "card1"}]
        assert dashboard.stats_duration_ms == 50.0
        assert dashboard.items_duration_ms == 100.0
        assert dashboard.locations_duration_ms == 75.0
        assert dashboard.cards_duration_ms == 60.0


class TestAggregationServiceInit:
    """Tests for AggregationService initialization."""

    def test_init_with_clients(self) -> None:
        """Test initialization with provided clients."""
        catalog_client = MagicMock()
        library_client = MagicMock()

        service = AggregationService(
            catalog_client=catalog_client,
            library_client=library_client,
            timeout_seconds=10.0,
        )

        assert service._catalog_client is catalog_client
        assert service._library_client is library_client
        assert service._timeout == 10.0

    def test_init_without_clients(self) -> None:
        """Test initialization without clients (lazy creation)."""
        service = AggregationService()

        assert service._catalog_client is None
        assert service._library_client is None
        assert service._timeout == 5.0  # default

    def test_init_custom_timeout(self) -> None:
        """Test initialization with custom timeout."""
        service = AggregationService(timeout_seconds=15.0)

        assert service._timeout == 15.0


class TestClose:
    """Tests for close method."""

    @pytest.mark.asyncio
    async def test_close_with_clients(self) -> None:
        """Test closing service with clients."""
        catalog_client = MagicMock()
        library_client = MagicMock()

        service = AggregationService(
            catalog_client=catalog_client,
            library_client=library_client,
        )

        # Mock close methods
        catalog_client.close = AsyncMock()
        library_client.close = AsyncMock()

        await service.close()

        catalog_client.close.assert_called_once()
        library_client.close.assert_called_once()

    @pytest.mark.asyncio
    async def test_close_without_clients(self) -> None:
        """Test closing service without clients."""
        service = AggregationService()

        # Should not raise
        await service.close()


class TestGetCatalogClient:
    """Tests for _get_catalog_client method."""

    def test_get_catalog_client_existing(self) -> None:
        """Test getting existing catalog client."""
        client = MagicMock()
        service = AggregationService(catalog_client=client)

        result = service._get_catalog_client()

        assert result is client
        assert service._catalog_client is client

    def test_get_catalog_client_create(self) -> None:
        """Test creating new catalog client."""
        service = AggregationService()

        with patch("bff_service.services.aggregation.CatalogServiceClient") as mock_cls:
            mock_instance = MagicMock()
            mock_cls.return_value = mock_instance

            result = service._get_catalog_client()

            assert result is mock_instance
            assert service._catalog_client is mock_instance


class TestGetLibraryClient:
    """Tests for _get_library_client method."""

    def test_get_library_client_existing(self) -> None:
        """Test getting existing library client."""
        client = MagicMock()
        service = AggregationService(library_client=client)

        result = service._get_library_client()

        assert result is client
        assert service._library_client is client

    def test_get_library_client_create(self) -> None:
        """Test creating new library client."""
        service = AggregationService()

        with patch("bff_service.services.aggregation.LibraryServiceClient") as mock_cls:
            mock_instance = MagicMock()
            mock_cls.return_value = mock_instance

            result = service._get_library_client()

            assert result is mock_instance
            assert service._library_client is mock_instance


class TestExecuteWithTimeout:
    """Tests for _execute_with_timeout method."""

    @pytest.mark.asyncio
    async def test_execute_success(self) -> None:
        """Test successful execution within timeout."""
        service = AggregationService(timeout_seconds=1.0)

        async def success_task():
            await asyncio.sleep(0.01)
            return {"result": "success"}

        result = await service._execute_with_timeout(success_task, "test_operation")

        assert result.success is True
        assert result.data == {"result": "success"}
        assert result.duration_ms > 0
        assert result.error is None

    @pytest.mark.asyncio
    async def test_execute_timeout(self) -> None:
        """Test execution timeout."""
        service = AggregationService(timeout_seconds=0.1)

        async def slow_task():
            await asyncio.sleep(1.0)
            return {"result": "success"}

        result = await service._execute_with_timeout(slow_task, "slow_operation")

        assert result.success is False
        assert "Timeout" in result.error
        assert result.data is None
        assert result.duration_ms > 0

    @pytest.mark.asyncio
    async def test_execute_exception(self) -> None:
        """Test execution with exception."""
        service = AggregationService()

        async def failing_task():
            raise ValueError("Test error")

        result = await service._execute_with_timeout(failing_task, "failing_operation")

        assert result.success is False
        assert "Test error" in result.error
        assert result.data is None
        assert result.duration_ms > 0


class TestGetDashboardData:
    """Tests for get_dashboard_data method."""

    @pytest.fixture
    def service(self) -> AggregationService:
        """Create aggregation service for testing."""
        catalog_client = MagicMock()
        library_client = MagicMock()

        # Mock close methods
        catalog_client.close = AsyncMock()
        library_client.close = AsyncMock()

        # Mock async methods
        catalog_client.search_cards = AsyncMock()
        library_client.get_stats = AsyncMock()
        library_client.list_items = AsyncMock()
        library_client.list_locations = AsyncMock()

        return AggregationService(
            catalog_client=catalog_client,
            library_client=library_client,
            timeout_seconds=5.0,
        )

    @pytest.mark.asyncio
    async def test_get_dashboard_data_success(self, service: AggregationService) -> None:
        """Test successful dashboard data retrieval."""
        tenant_id = str(uuid4())
        user_id = str(uuid4())

        # Mock service client responses
        service._catalog_client.search_cards.return_value = [
            {"id": "card1", "name": "Lightning Bolt"},
            {"id": "card2", "name": "Black Lotus"},
        ]
        service._library_client.get_stats.return_value = {
            "total_cards": 100,
            "total_value": 5000.0,
        }
        service._library_client.list_items.return_value = {
            "items": [{"id": "item1"}],
            "total": 1,
        }
        service._library_client.list_locations.return_value = [
            {"id": "loc1", "name": "Binder 1"},
        ]

        dashboard = await service.get_dashboard_data(
            tenant_id=tenant_id,
            user_id=user_id,
            recent_items_limit=5,
            popular_cards_limit=5,
        )

        assert dashboard.stats is not None
        assert dashboard.stats["total_cards"] == 100
        assert dashboard.recent_items is not None
        assert len(dashboard.recent_items) == 1
        assert dashboard.locations is not None
        assert len(dashboard.locations) == 1
        assert dashboard.popular_cards is not None
        assert len(dashboard.popular_cards) == 2

    @pytest.mark.asyncio
    async def test_get_dashboard_data_partial_failure(self, service: AggregationService) -> None:
        """Test dashboard with some services failing."""
        tenant_id = str(uuid4())
        user_id = str(uuid4())

        # Mock one service to fail
        service._library_client.get_stats = AsyncMock(side_effect=Exception("DB error"))
        service._library_client.list_items.return_value = {"items": [], "total": 0}
        service._library_client.list_locations.return_value = []
        service._catalog_client.search_cards.return_value = []

        dashboard = await service.get_dashboard_data(
            tenant_id=tenant_id,
            user_id=user_id,
        )

        # Should still return dashboard with partial data
        assert dashboard is not None
        assert dashboard.stats is None  # Failed
        assert dashboard.recent_items == []
        assert dashboard.locations == []
        assert dashboard.popular_cards == []

    @pytest.mark.asyncio
    async def test_get_dashboard_data_custom_limits(self, service: AggregationService) -> None:
        """Test dashboard with custom limits."""
        tenant_id = str(uuid4())
        user_id = str(uuid4())

        service._catalog_client.search_cards.return_value = []
        service._library_client.get_stats.return_value = {}
        service._library_client.list_items.return_value = {"items": [], "total": 0}
        service._library_client.list_locations.return_value = []

        dashboard = await service.get_dashboard_data(
            tenant_id=tenant_id,
            user_id=user_id,
            recent_items_limit=10,
            popular_cards_limit=20,
        )

        # Verify the service was called with correct limits
        service._library_client.list_items.assert_called_once_with(
            page=1, limit=10, tenant_id=tenant_id, user_id=user_id
        )
        service._catalog_client.search_cards.assert_called_once_with(
            limit=20, tenant_id=tenant_id, user_id=user_id
        )


class TestGetCardWithInventory:
    """Tests for get_card_with_inventory method."""

    @pytest.fixture
    def service(self) -> AggregationService:
        """Create aggregation service for testing."""
        catalog_client = MagicMock()
        library_client = MagicMock()

        catalog_client.close = AsyncMock()
        library_client.close = AsyncMock()

        catalog_client.get_card_by_id = AsyncMock()
        library_client.list_items = AsyncMock()

        return AggregationService(
            catalog_client=catalog_client,
            library_client=library_client,
            timeout_seconds=5.0,
        )

    @pytest.mark.asyncio
    async def test_get_card_with_inventory_success(self, service: AggregationService) -> None:
        """Test getting card with inventory."""
        tenant_id = str(uuid4())
        user_id = str(uuid4())
        card_id = "card-123"

        service._catalog_client.get_card_by_id.return_value = {
            "id": card_id,
            "name": "Lightning Bolt",
            "mana_cost": "{R}",
        }

        service._library_client.list_items.return_value = {
            "items": [
                {"id": "item1", "condition": "NM", "location": {"id": "loc1"}},
                {"id": "item2", "condition": "LP", "location": {"id": "loc2"}},
            ],
            "total": 2,
        }

        result = await service.get_card_with_inventory(
            card_id=card_id,
            tenant_id=tenant_id,
            user_id=user_id,
        )

        assert result.card is not None
        assert result.card["id"] == card_id
        assert result.total_quantity == 2
        assert len(result.inventory_items) == 2
        assert len(result.locations) == 2

    @pytest.mark.asyncio
    async def test_get_card_with_inventory_not_found(self, service: AggregationService) -> None:
        """Test getting card that doesn't exist."""
        tenant_id = str(uuid4())
        user_id = str(uuid4())
        card_id = "not-found"

        service._catalog_client.get_card_by_id.return_value = None
        service._library_client.list_items.return_value = {"items": [], "total": 0}

        result = await service.get_card_with_inventory(
            card_id=card_id,
            tenant_id=tenant_id,
            user_id=user_id,
        )

        assert result.card is None
        assert result.total_quantity == 0

    @pytest.mark.asyncio
    async def test_get_card_with_inventory_no_inventory(self, service: AggregationService) -> None:
        """Test getting card with no inventory items."""
        tenant_id = str(uuid4())
        user_id = str(uuid4())
        card_id = "card-123"

        service._catalog_client.get_card_by_id.return_value = {
            "id": card_id,
            "name": "Lightning Bolt",
        }

        service._library_client.list_items.return_value = {
            "items": [],
            "total": 0,
        }

        result = await service.get_card_with_inventory(
            card_id=card_id,
            tenant_id=tenant_id,
            user_id=user_id,
        )

        assert result.card is not None
        assert result.total_quantity == 0
        assert result.inventory_items == []
        assert result.locations == []


class TestSearchWithInventory:
    """Tests for search_with_inventory method."""

    @pytest.fixture
    def service(self) -> AggregationService:
        """Create aggregation service for testing."""
        catalog_client = MagicMock()
        library_client = MagicMock()

        catalog_client.close = AsyncMock()
        library_client.close = AsyncMock()

        catalog_client.search_cards = AsyncMock()
        library_client.list_items = AsyncMock()

        return AggregationService(
            catalog_client=catalog_client,
            library_client=library_client,
            timeout_seconds=5.0,
        )

    @pytest.mark.asyncio
    async def test_search_with_inventory_success(self, service: AggregationService) -> None:
        """Test searching cards with inventory."""
        tenant_id = str(uuid4())
        user_id = str(uuid4())

        service._catalog_client.search_cards.return_value = [
            {"id": "card1", "name": "Lightning Bolt"},
            {"id": "card2", "name": "Black Lotus"},
        ]

        service._library_client.list_items.return_value = {
            "items": [{"id": "item1"}],
            "total": 1,
        }

        results = await service.search_with_inventory(
            query="bolt",
            tenant_id=tenant_id,
            user_id=user_id,
            limit=10,
        )

        assert len(results) == 2
        assert results[0].catalog_card["id"] == "card1"
        assert results[1].catalog_card["id"] == "card2"

    @pytest.mark.asyncio
    async def test_search_with_inventory_no_results(self, service: AggregationService) -> None:
        """Test search with no catalog results."""
        tenant_id = str(uuid4())
        user_id = str(uuid4())

        service._catalog_client.search_cards.return_value = []

        results = await service.search_with_inventory(
            query="nonexistent",
            tenant_id=tenant_id,
            user_id=user_id,
            limit=10,
        )

        assert results == []

    @pytest.mark.asyncio
    async def test_search_with_inventory_custom_limit(self, service: AggregationService) -> None:
        """Test search with custom limit."""
        tenant_id = str(uuid4())
        user_id = str(uuid4())

        # Mock catalog to return only 2 results when limit=2
        service._catalog_client.search_cards.return_value = [
            {"id": "card1"},
            {"id": "card2"},
        ]

        service._library_client.list_items.return_value = {"items": [], "total": 0}

        results = await service.search_with_inventory(
            query="test",
            tenant_id=tenant_id,
            user_id=user_id,
            limit=2,
        )

        # Verify catalog was called with the limit
        service._catalog_client.search_cards.assert_called_once_with(
            name="test", limit=2, tenant_id=tenant_id, user_id=user_id
        )
        # Results match what catalog returned
        assert len(results) == 2

    @pytest.mark.asyncio
    async def test_search_with_inventory_inventory_failure(self, service: AggregationService) -> None:
        """Test search with inventory service failure."""
        tenant_id = str(uuid4())
        user_id = str(uuid4())

        service._catalog_client.search_cards.return_value = [
            {"id": "card1", "name": "Lightning Bolt"},
        ]

        service._library_client.list_items.side_effect = Exception("Service down")

        results = await service.search_with_inventory(
            query="bolt",
            tenant_id=tenant_id,
            user_id=user_id,
        )

        assert len(results) == 1
        assert results[0].catalog_card["id"] == "card1"
        assert results[0].total_in_inventory == 0


class TestAnalyzeCollection:
    """Tests for analyze_collection method."""

    @pytest.fixture
    def service(self) -> AggregationService:
        """Create aggregation service for testing."""
        catalog_client = MagicMock()
        library_client = MagicMock()

        catalog_client.close = AsyncMock()
        library_client.close = AsyncMock()

        catalog_client.resolve_card = AsyncMock()
        library_client.list_items = AsyncMock()

        return AggregationService(
            catalog_client=catalog_client,
            library_client=library_client,
            timeout_seconds=5.0,
        )

    @pytest.mark.asyncio
    async def test_analyze_collection_success(self, service: AggregationService) -> None:
        """Test successful collection analysis."""
        tenant_id = str(uuid4())
        user_id = str(uuid4())

        # Mock resolve_card to return different candidates based on card name
        def mock_resolve(raw_text: str, **kwargs):
            if raw_text == "Lightning Bolt":
                return {
                    "candidates": [
                        {
                            "id": "card-1",
                            "name": "Lightning Bolt",
                            "set_code": "LEA",
                            "prices": {"usd": 5.0},
                        },
                    ]
                }
            elif raw_text == "Black Lotus":
                return {
                    "candidates": [
                        {
                            "id": "card-2",
                            "name": "Black Lotus",
                            "set_code": "LEA",
                            "prices": {"usd": 100.0},
                        },
                    ]
                }
            return {"candidates": []}

        service._catalog_client.resolve_card.side_effect = mock_resolve

        # Mock list_items to return different quantities based on card_id
        def mock_list_items(**kwargs):
            card_id = kwargs.get("catalog_card_id")
            if card_id == "card-1":
                # Lightning Bolt: 3 copies
                return {"items": [{"id": "item1"}, {"id": "item2"}, {"id": "item3"}], "total": 3}
            elif card_id == "card-2":
                # Black Lotus: 0 copies
                return {"items": [], "total": 0}
            return {"items": [], "total": 0}

        service._library_client.list_items.side_effect = mock_list_items

        result = await service.analyze_collection(
            card_names=["Lightning Bolt", "Black Lotus"],
            tenant_id=tenant_id,
            user_id=user_id,
        )

        assert "cards" in result
        assert "summary" in result
        assert result["summary"]["total_cards"] == 2
        assert result["summary"]["total_unique"] == 2
        # Lightning Bolt: $5.00 * 3 = $15.00, Black Lotus: $100.00 * 0 = $0.00
        assert result["summary"]["estimated_value_usd"] == 15.0

    @pytest.mark.asyncio
    async def test_analyze_collection_card_not_found(self, service: AggregationService) -> None:
        """Test analysis with card not found in catalog."""
        tenant_id = str(uuid4())
        user_id = str(uuid4())

        service._catalog_client.resolve_card.return_value = {
            "candidates": []
        }

        result = await service.analyze_collection(
            card_names=["Unknown Card"],
            tenant_id=tenant_id,
            user_id=user_id,
        )

        cards = result["cards"]
        assert len(cards) == 1
        assert cards[0]["catalog"] is None
        assert cards[0]["inventory"] is None

    @pytest.mark.asyncio
    async def test_analyze_collection_service_error(self, service: AggregationService) -> None:
        """Test analysis with service errors."""
        tenant_id = str(uuid4())
        user_id = str(uuid4())

        service._catalog_client.resolve_card.side_effect = Exception("Catalog down")

        result = await service.analyze_collection(
            card_names=["Lightning Bolt"],
            tenant_id=tenant_id,
            user_id=user_id,
        )

        cards = result["cards"]
        assert len(cards) == 1
        # Card resolution failed, so catalog should be None
        assert cards[0]["catalog"] is None

    @pytest.mark.asyncio
    async def test_analyze_collection_empty_list(self, service: AggregationService) -> None:
        """Test analysis with empty card list."""
        tenant_id = str(uuid4())
        user_id = str(uuid4())

        result = await service.analyze_collection(
            card_names=[],
            tenant_id=tenant_id,
            user_id=user_id,
        )

        assert result["cards"] == []
        assert result["summary"]["total_cards"] == 0
        assert result["summary"]["total_unique"] == 0
        assert result["summary"]["estimated_value_usd"] == 0.0

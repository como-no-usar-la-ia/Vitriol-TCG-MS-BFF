"""Aggregation service for combining data from multiple downstream services.

Provides parallel execution, result combination, and caching for
aggregated endpoints.
"""

import asyncio
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, TypeVar

from structlog import get_logger

from bff_service.services.catalog_client import CatalogServiceClient
from bff_service.services.library_client import LibraryServiceClient

logger = get_logger(__name__)

T = TypeVar("T")


@dataclass(frozen=True)
class AggregationResult:
    """Result of an aggregation operation."""

    success: bool
    data: Any | None = None
    error: str | None = None
    duration_ms: float = 0.0


@dataclass
class AggregateDashboardData:
    """Aggregated dashboard data."""

    stats: dict[str, Any] | None = None
    recent_items: list[dict] | None = None
    locations: list[dict] | None = None
    popular_cards: list[dict] | None = None

    # Timing info
    stats_duration_ms: float = 0.0
    items_duration_ms: float = 0.0
    locations_duration_ms: float = 0.0
    cards_duration_ms: float = 0.0


@dataclass
class CardWithInventory:
    """Card from catalog with inventory information."""

    card: dict | None = None
    inventory_items: list[dict] = field(default_factory=list)
    total_quantity: int = 0
    locations: list[dict] = field(default_factory=list)

    def to_dict(self) -> dict:
        """Convert to dictionary for JSON response."""
        return {
            "card": self.card,
            "inventory": self.inventory_items,
            "total_quantity": self.total_quantity,
            "locations": self.locations,
        }


@dataclass
class SearchResultWithInventory:
    """Search result with inventory information."""

    catalog_card: dict | None = None
    inventory_items: list[dict] = field(default_factory=list)
    total_in_inventory: int = 0

    def to_dict(self) -> dict:
        """Convert to dictionary for JSON response."""
        return {
            "card": self.catalog_card,
            "inventory": self.inventory_items,
            "total_in_inventory": self.total_in_inventory,
        }


class AggregationService:
    """Service for aggregating data from multiple downstream services.

    Provides parallel execution of service calls and result combination.
    """

    def __init__(
        self,
        catalog_client: CatalogServiceClient | None = None,
        library_client: LibraryServiceClient | None = None,
        timeout_seconds: float | None = None,
    ) -> None:
        """Initialize aggregation service.

        Args:
            catalog_client: Catalog service client (auto-created if None)
            library_client: Library service client (auto-created if None)
            timeout_seconds: Timeout for individual service calls (default from config)
        """
        from bff_service.config import get_settings

        settings = get_settings()
        self._catalog_client = catalog_client
        self._library_client = library_client
        self._timeout = timeout_seconds if timeout_seconds is not None else settings.aggregation_timeout_seconds

    async def close(self) -> None:
        """Close service clients."""
        if self._catalog_client:
            await self._catalog_client.close()
        if self._library_client:
            await self._library_client.close()

    def _get_catalog_client(self) -> CatalogServiceClient:
        """Get or create catalog client.

        Returns:
            CatalogServiceClient instance
        """
        if self._catalog_client is None:
            self._catalog_client = CatalogServiceClient()
        return self._catalog_client

    def _get_library_client(self) -> LibraryServiceClient:
        """Get or create library client.

        Returns:
            LibraryServiceClient instance
        """
        if self._library_client is None:
            self._library_client = LibraryServiceClient()
        return self._library_client

    async def _execute_with_timeout(
        self, coro: Callable[[], T], operation: str
    ) -> AggregationResult:
        """Execute coroutine with timeout.

        Args:
            coro: Coroutine to execute
            operation: Operation name for logging

        Returns:
            AggregationResult with outcome
        """
        start = datetime.now(UTC)
        try:
            result = await asyncio.wait_for(coro(), timeout=self._timeout)
            duration = (datetime.now(UTC) - start).total_seconds() * 1000
            return AggregationResult(
                success=True, data=result, duration_ms=duration
            )
        except asyncio.TimeoutError:
            duration = (datetime.now(UTC) - start).total_seconds() * 1000
            logger.warning(
                "Aggregation timeout", operation=operation, duration_ms=duration
            )
            return AggregationResult(
                success=False,
                error=f"Timeout after {self._timeout}s",
                duration_ms=duration,
            )
        except Exception as e:
            duration = (datetime.now(UTC) - start).total_seconds() * 1000
            logger.error(
                "Aggregation error", operation=operation, error=str(e), duration_ms=duration
            )
            return AggregationResult(
                success=False, error=str(e), duration_ms=duration
            )

    async def get_dashboard_data(
        self,
        tenant_id: str,
        user_id: str,
        recent_items_limit: int = 5,
        popular_cards_limit: int = 5,
    ) -> AggregateDashboardData:
        """Get aggregated dashboard data.

        Fetches stats, recent items, locations, and popular cards in parallel.

        Args:
            tenant_id: Tenant ID
            user_id: User ID
            recent_items_limit: Number of recent items to fetch
            popular_cards_limit: Number of popular cards to fetch

        Returns:
            AggregateDashboardData with combined information
        """
        catalog_client = self._get_catalog_client()
        library_client = self._get_library_client()

        # Execute all queries in parallel
        results = await asyncio.gather(
            self._execute_with_timeout(
                lambda: library_client.get_stats(
                    tenant_id=tenant_id, user_id=user_id
                ),
                "get_stats",
            ),
            self._execute_with_timeout(
                lambda: library_client.list_items(
                    page=1,
                    limit=recent_items_limit,
                    tenant_id=tenant_id,
                    user_id=user_id,
                ),
                "list_items",
            ),
            self._execute_with_timeout(
                lambda: library_client.list_locations(
                    tenant_id=tenant_id, user_id=user_id
                ),
                "list_locations",
            ),
            self._execute_with_timeout(
                lambda: catalog_client.search_cards(
                    limit=popular_cards_limit, tenant_id=tenant_id, user_id=user_id
                ),
                "search_cards",
            ),
            return_exceptions=True,
        )

        # Process results
        stats_result = results[0]
        items_result = results[1]
        locations_result = results[2]
        cards_result = results[3]

        dashboard = AggregateDashboardData()

        # Stats
        if isinstance(stats_result, AggregationResult):
            dashboard.stats_duration_ms = stats_result.duration_ms
            dashboard.stats = stats_result.data if stats_result.success else None
        elif isinstance(stats_result, Exception):
            logger.error("Stats aggregation failed", error=str(stats_result))

        # Recent items
        if isinstance(items_result, AggregationResult):
            dashboard.items_duration_ms = items_result.duration_ms
            if items_result.success and items_result.data:
                dashboard.recent_items = items_result.data.get("items", [])
        elif isinstance(items_result, Exception):
            logger.error("Items aggregation failed", error=str(items_result))

        # Locations
        if isinstance(locations_result, AggregationResult):
            dashboard.locations_duration_ms = locations_result.duration_ms
            dashboard.locations = (
                locations_result.data if locations_result.success else None
            )
        elif isinstance(locations_result, Exception):
            logger.error("Locations aggregation failed", error=str(locations_result))

        # Popular cards (catalog)
        if isinstance(cards_result, AggregationResult):
            dashboard.cards_duration_ms = cards_result.duration_ms
            dashboard.popular_cards = (
                cards_result.data if cards_result.success else None
            )
        elif isinstance(cards_result, Exception):
            logger.error("Cards aggregation failed", error=str(cards_result))

        return dashboard

    async def get_card_with_inventory(
        self,
        card_id: str,
        tenant_id: str,
        user_id: str,
    ) -> CardWithInventory:
        """Get card from catalog with inventory information.

        Args:
            card_id: Catalog card ID
            tenant_id: Tenant ID
            user_id: User ID

        Returns:
            CardWithInventory with card and inventory data
        """
        catalog_client = self._get_catalog_client()
        library_client = self._get_library_client()

        # Execute in parallel
        card_result, items_result = await asyncio.gather(
            self._execute_with_timeout(
                lambda: catalog_client.get_card_by_id(
                    card_id=card_id, tenant_id=tenant_id, user_id=user_id
                ),
                "get_card_by_id",
            ),
            self._execute_with_timeout(
                lambda: library_client.list_items(
                    page=1,
                    limit=100,  # Get all items for this card
                    tenant_id=tenant_id,
                    user_id=user_id,
                    catalog_card_id=card_id,
                ),
                "list_inventory_items",
            ),
            return_exceptions=True,
        )

        result = CardWithInventory()

        # Process card result
        if isinstance(card_result, AggregationResult) and card_result.success:
            result.card = card_result.data
        elif isinstance(card_result, Exception):
            logger.error("Card fetch failed", error=str(card_result))

        # Process inventory result
        if isinstance(items_result, AggregationResult) and items_result.success:
            items_data = items_result.data
            if items_data:
                result.inventory_items = items_data.get("items", [])
                result.total_quantity = items_data.get("total", 0)

                # Extract unique locations
                locations_set = {}
                for item in result.inventory_items:
                    location = item.get("location")
                    if location and location.get("id"):
                        locations_set[location["id"]] = location
                result.locations = list(locations_set.values())

        return result

    async def search_with_inventory(
        self,
        query: str,
        tenant_id: str,
        user_id: str,
        limit: int = 10,
    ) -> list[SearchResultWithInventory]:
        """Search catalog cards with inventory information.

        Args:
            query: Search query
            tenant_id: Tenant ID
            user_id: User ID
            limit: Maximum results

        Returns:
            List of SearchResultWithInventory
        """
        catalog_client = self._get_catalog_client()
        library_client = self._get_library_client()

        # First, search catalog
        catalog_result = await self._execute_with_timeout(
            lambda: catalog_client.search_cards(
                name=query, limit=limit, tenant_id=tenant_id, user_id=user_id
            ),
            "search_catalog",
        )

        if not catalog_result.success or not catalog_result.data:
            return []

        cards = catalog_result.data
        results: list[SearchResultWithInventory] = []

        # For each card, fetch inventory in parallel
        inventory_tasks = []
        for card in cards:
            card_id = card.get("id")
            if card_id:
                inventory_tasks.append(
                    self._execute_with_timeout(
                        lambda cid=card_id: library_client.list_items(
                            page=1,
                            limit=100,
                            tenant_id=tenant_id,
                            user_id=user_id,
                            catalog_card_id=cid,
                        ),
                        f"get_inventory_{card_id}",
                    )
                )

        inventory_results = await asyncio.gather(*inventory_tasks, return_exceptions=True)

        # Combine results
        for i, card in enumerate(cards):
            search_result = SearchResultWithInventory(catalog_card=card)

            inventory_result = inventory_results[i] if i < len(inventory_results) else None
            if (
                isinstance(inventory_result, AggregationResult)
                and inventory_result.success
                and inventory_result.data
            ):
                items_data = inventory_result.data
                search_result.inventory_items = items_data.get("items", [])
                search_result.total_in_inventory = items_data.get("total", 0)

            results.append(search_result)

        return results

    async def analyze_collection(
        self,
        card_names: list[str],
        tenant_id: str,
        user_id: str,
    ) -> dict:
        """Analyze a list of card names with inventory and pricing.

        Args:
            card_names: List of card names to analyze
            tenant_id: Tenant ID
            user_id: User ID

        Returns:
            Dictionary with analysis results
        """
        catalog_client = self._get_catalog_client()
        library_client = self._get_library_client()

        # Resolve all cards in parallel
        resolve_tasks = []
        for name in card_names:
            resolve_tasks.append(
                self._execute_with_timeout(
                    lambda n=name: catalog_client.resolve_card(
                        raw_text=n, tenant_id=tenant_id, user_id=user_id
                    ),
                    f"resolve_{name}",
                )
            )

        resolve_results = await asyncio.gather(*resolve_tasks, return_exceptions=True)

        cards_data = []
        total_value = 0.0
        total_unique = 0

        for i, name in enumerate(card_names):
            card_entry: dict[str, Any] = {"name": name}
            resolve_result = resolve_results[i] if i < len(resolve_results) else None

            catalog_card = None
            if (
                isinstance(resolve_result, AggregationResult)
                and resolve_result.success
                and resolve_result.data
            ):
                resolve_data = resolve_result.data
                candidates = resolve_data.get("candidates", [])
                if candidates:
                    catalog_card = candidates[0]

            card_entry["catalog"] = catalog_card
            if catalog_card:
                total_unique += 1

                # Get inventory for this card
                card_id = catalog_card.get("id")
                if card_id:
                    inventory_result = await self._execute_with_timeout(
                        lambda cid=card_id: library_client.list_items(
                            page=1,
                            limit=100,
                            tenant_id=tenant_id,
                            user_id=user_id,
                            catalog_card_id=cid,
                        ),
                        f"inventory_{card_id}",
                    )

                    if (
                        isinstance(inventory_result, AggregationResult)
                        and inventory_result.success
                        and inventory_result.data
                    ):
                        items_data = inventory_result.data
                        card_entry["inventory"] = {
                            "items": items_data.get("items", []),
                            "total": items_data.get("total", 0),
                        }
                    else:
                        card_entry["inventory"] = {"items": [], "total": 0}

                # Price info (from catalog card if available)
                price = catalog_card.get("prices", {}).get("usd")
                if price:
                    card_entry["price"] = {"usd": price}
                    # Add to total value based on inventory quantity
                    qty = card_entry.get("inventory", {}).get("total", 0)
                    total_value += float(price) * qty
            else:
                card_entry["catalog"] = None
                card_entry["inventory"] = None
                card_entry["price"] = None

            cards_data.append(card_entry)

        return {
            "cards": cards_data,
            "summary": {
                "total_cards": len(card_names),
                "total_unique": total_unique,
                "estimated_value_usd": round(total_value, 2),
            },
        }


__all__ = [
    "AggregationService",
    "AggregateDashboardData",
    "CardWithInventory",
    "SearchResultWithInventory",
    "AggregationResult",
]

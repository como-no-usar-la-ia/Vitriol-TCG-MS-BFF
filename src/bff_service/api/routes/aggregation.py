"""Aggregation API routes for BFF.

Endpoints that combine data from multiple downstream services
(Catalog, Library) into single, optimized responses.
"""

from typing import Annotated

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from bff_service.api.dependencies import AuthCurrentUser
from bff_service.services.aggregation import (
    AggregationService,
    CardWithInventory,
    SearchResultWithInventory,
)

router = APIRouter()


# ================================================================================
# Request/Response Schemas
# ================================================================================


class DashboardResponse(BaseModel):
    """Response schema for dashboard endpoint."""

    stats: dict | None = None
    recent_items: list | None = None
    locations: list | None = None
    popular_cards: list | None = None


class CardWithInventoryResponse(BaseModel):
    """Response schema for card with inventory."""

    card: dict | None = None
    inventory: list = Field(default_factory=list)
    total_quantity: int = 0
    locations: list = Field(default_factory=list)


class SearchWithInventoryResponse(BaseModel):
    """Response schema for search with inventory."""

    results: list = Field(default_factory=list)
    total_catalog: int = 0
    total_in_inventory: int = 0


class AnalyzeCollectionRequest(BaseModel):
    """Request schema for collection analysis."""

    card_names: list[str] = Field(
        ...,
        min_length=1,
        max_length=50,
        description="List of card names to analyze",
    )


class AnalyzedCard(BaseModel):
    """Single card analysis result."""

    name: str
    catalog: dict | None = None
    inventory: dict | None = None
    price: dict | None = None


class AnalysisSummary(BaseModel):
    """Summary of collection analysis."""

    total_cards: int
    total_unique: int
    estimated_value_usd: float


class AnalyzeCollectionResponse(BaseModel):
    """Response schema for collection analysis."""

    cards: list[AnalyzedCard]
    summary: AnalysisSummary


# ================================================================================
# Dashboard Endpoint
# ================================================================================


@router.get(
    "/dashboard",
    response_model=DashboardResponse,
    tags=["Aggregation"],
    summary="Get user dashboard",
)
async def get_dashboard(
    user: AuthCurrentUser,
    recent_items_limit: int = Query(5, ge=1, le=20, description="Recent items limit"),
    popular_cards_limit: int = Query(5, ge=1, le=20, description="Popular cards limit"),
) -> dict:
    """Get aggregated dashboard data.

    Combines data from multiple services in parallel:
    - Library statistics
    - Recent inventory items
    - Library locations
    - Popular catalog cards

    Args:
        user: Authenticated user from JWT
        recent_items_limit: Number of recent items to return
        popular_cards_limit: Number of popular cards to return

    Returns:
        Dashboard data with stats, items, locations, and cards

    Raises:
        500: Aggregation service error
    """
    service = AggregationService()

    try:
        dashboard = await service.get_dashboard_data(
            tenant_id=str(user.tenant_id),
            user_id=str(user.user_id),
            recent_items_limit=recent_items_limit,
            popular_cards_limit=popular_cards_limit,
        )

        return {
            "stats": dashboard.stats,
            "recent_items": dashboard.recent_items,
            "locations": dashboard.locations,
            "popular_cards": dashboard.popular_cards,
        }
    finally:
        await service.close()


# ================================================================================
# Card with Inventory Endpoint
# ================================================================================


@router.get(
    "/cards/{card_id}",
    response_model=CardWithInventoryResponse,
    tags=["Aggregation"],
    summary="Get card with inventory",
)
async def get_card_with_inventory(
    card_id: str,
    user: AuthCurrentUser,
) -> dict:
    """Get card from catalog with inventory information.

    Combines catalog card data with user's inventory for that card.

    Args:
        card_id: Catalog card ID (e.g., Scryfall ID)
        user: Authenticated user from JWT

    Returns:
        Card data with inventory items, quantities, and locations

    Raises:
        404: Card not found
        500: Aggregation service error
    """
    service = AggregationService()

    try:
        result = await service.get_card_with_inventory(
            card_id=card_id,
            tenant_id=str(user.tenant_id),
            user_id=str(user.user_id),
        )

        return result.to_dict()
    finally:
        await service.close()


# ================================================================================
# Search with Inventory Endpoint
# ================================================================================


@router.get(
    "/search",
    response_model=SearchWithInventoryResponse,
    tags=["Aggregation"],
    summary="Search with inventory info",
)
async def search_with_inventory(
    user: AuthCurrentUser,
    q: str = Query(..., min_length=1, max_length=100, description="Search query"),
    limit: int = Query(10, ge=1, le=50, description="Maximum results"),
) -> dict:
    """Search catalog cards with inventory information.

    Searches the catalog and enriches results with user's inventory data.

    Args:
        user: Authenticated user from JWT
        q: Search query (card name)
        limit: Maximum number of results

    Returns:
        Search results with inventory information

    Raises:
        500: Aggregation service error
    """
    service = AggregationService()

    try:
        results = await service.search_with_inventory(
            query=q,
            tenant_id=str(user.tenant_id),
            user_id=str(user.user_id),
            limit=limit,
        )

        # Convert to response format
        response_results = [r.to_dict() for r in results]
        total_in_inventory = sum(r.total_in_inventory for r in results)

        return {
            "results": response_results,
            "total_catalog": len(results),
            "total_in_inventory": total_in_inventory,
        }
    finally:
        await service.close()


# ================================================================================
# Collection Analysis Endpoint
# ================================================================================


@router.post(
    "/collection/analyze",
    response_model=AnalyzeCollectionResponse,
    tags=["Aggregation"],
    summary="Analyze card collection",
)
async def analyze_collection(
    request: AnalyzeCollectionRequest,
    user: AuthCurrentUser,
) -> dict:
    """Analyze a list of card names.

    Resolves card names to catalog entries and fetches inventory information.

    Args:
        request: Request with list of card names
        user: Authenticated user from JWT

    Returns:
        Analysis results with catalog info, inventory, and pricing

    Raises:
        400: Invalid request
        500: Aggregation service error
    """
    service = AggregationService()

    try:
        analysis = await service.analyze_collection(
            card_names=request.card_names,
            tenant_id=str(user.tenant_id),
            user_id=str(user.user_id),
        )

        # Convert to response format
        cards = [
            AnalyzedCard(
                name=card["name"],
                catalog=card.get("catalog"),
                inventory=card.get("inventory"),
                price=card.get("price"),
            )
            for card in analysis["cards"]
        ]

        return {
            "cards": cards,
            "summary": analysis["summary"],
        }
    finally:
        await service.close()


__all__ = ["router"]

"""Search proxy routes for BFF API Gateway.

Proxies requests to the Search Service while propagating
tenant/user context from JWT authentication.
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Body, Depends, Query, Request
from pydantic import BaseModel, Field

from bff_service.api.dependencies import CurrentUser, AuthCurrentUser
from bff_service.services.search_client import SearchServiceClient
from bff_service.services.vector_client import VectorServiceClient
from bff_service.services.library_client import LibraryServiceClient

router = APIRouter()


# ================================================================================
# Request/Response Schemas
# ================================================================================


class SearchRequest(BaseModel):
    """Request schema for catalog search."""

    query: str = Field(..., min_length=1, max_length=200, description="Search query")
    page: int = Field(1, ge=1, description="Page number")
    limit: int = Field(50, ge=1, le=100, description="Results per page")
    game_id: UUID | None = Field(None, description="Filter by game ID")
    set_code: str | None = Field(None, description="Filter by set code")
    rarity: str | None = Field(None, description="Filter by rarity")
    colors: list[str] | None = Field(None, description="Color filter (W,U,B,R,G,C)")
    color_mode: str = Field("include", pattern="^(exact|include|any)$", description="Color mode")
    min_cmc: float | None = Field(None, ge=0, le=20, description="Minimum CMC")
    max_cmc: float | None = Field(None, ge=0, le=20, description="Maximum CMC")
    min_price: float | None = Field(None, ge=0, description="Minimum price USD")
    max_price: float | None = Field(None, ge=0, description="Maximum price USD")
    card_type: str | None = Field(None, description="Filter by card type")
    is_foil: bool = Field(False, description="Only foil cards")


class SuggestRequest(BaseModel):
    """Request schema for autocomplete suggestions."""

    query: str = Field(..., min_length=1, max_length=200, description="Search query")
    limit: int = Field(10, ge=1, le=50, description="Number of suggestions")
    game_id: UUID | None = Field(None, description="Filter by game ID")


class SearchResponse(BaseModel):
    """Response schema for catalog search."""

    items: list[dict] = Field(default_factory=list)
    total: int = 0
    page: int = 1
    limit: int = 50
    has_next: bool = False
    query: str = ""


class SuggestResponse(BaseModel):
    """Response schema for autocomplete suggestions."""

    items: list[dict] = Field(default_factory=list)
    query: str = ""


class MetadataResponse(BaseModel):
    """Response schema for metadata endpoints."""

    items: list[dict] | list[str] = Field(default_factory=list)


# ================================================================================
# Endpoints
# ================================================================================


@router.post(
    "/search",
    response_model=SearchResponse,
    tags=["Search"],
    summary="Search catalog cards",
)
async def search(
    request_data: SearchRequest,
    user: AuthCurrentUser,
) -> dict:
    """Search catalog cards with filters.

    Uses fuzzy text search on name and type_line.
    Supports filtering by game, set, rarity, colors, CMC, price, and card type.

    Args:
        request_data: Search request with query and filters
        user: Authenticated user from JWT

    Returns:
        Search response with items, total, page, limit, has_next

    Raises:
        400: Invalid request parameters
        500: Search service error
    """
    client = SearchServiceClient()

    try:
        return await client.search(
            query=request_data.query,
            page=request_data.page,
            limit=request_data.limit,
            game_id=request_data.game_id,
            set_code=request_data.set_code,
            rarity=request_data.rarity,
            colors=request_data.colors,
            color_mode=request_data.color_mode,
            min_cmc=request_data.min_cmc,
            max_cmc=request_data.max_cmc,
            min_price=request_data.min_price,
            max_price=request_data.max_price,
            card_type=request_data.card_type,
            is_foil=request_data.is_foil,
            tenant_id=user.tenant_id,
            user_id=user.user_id,
        )
    finally:
        await client.close()


@router.get(
    "/search",
    response_model=SearchResponse,
    tags=["Search"],
    summary="Search catalog cards (GET)",
)
async def search_get(
    user: AuthCurrentUser,
    q: str = Query(..., min_length=1, max_length=200, description="Search query"),
    page: int = Query(1, ge=1, description="Page number"),
    limit: int = Query(50, ge=1, le=100, description="Results per page"),
    game_id: UUID | None = Query(None, description="Filter by game ID"),
    set_code: str | None = Query(None, description="Filter by set code"),
    rarity: str | None = Query(None, description="Filter by rarity"),
    colors: str | None = Query(None, description="Colors: W,U,B,R,G,C (comma-separated)"),
    color_mode: str = Query("include", pattern="^(exact|include|any)$", description="Color mode"),
    min_cmc: float | None = Query(None, ge=0, le=20, description="Minimum CMC"),
    max_cmc: float | None = Query(None, ge=0, le=20, description="Maximum CMC"),
    min_price: float | None = Query(None, ge=0, description="Minimum price USD"),
    max_price: float | None = Query(None, ge=0, description="Maximum price USD"),
    card_type: str | None = Query(None, description="Filter by card type"),
    is_foil: bool = Query(False, description="Only foil cards"),
) -> dict:
    """Search catalog cards via GET (for URL sharing).

    All parameters from POST /search are available as query parameters.

    Args:
        user: Authenticated user from JWT
        q: Search query
        page: Page number
        limit: Results per page
        game_id: Filter by game ID
        set_code: Filter by set code
        rarity: Filter by rarity
        colors: Colors (comma-separated)
        color_mode: Color matching mode
        min_cmc: Minimum CMC
        max_cmc: Maximum CMC
        min_price: Minimum price USD
        max_price: Maximum price USD
        card_type: Filter by card type
        is_foil: Only foil cards

    Returns:
        Search response with items, total, page, limit, has_next

    Raises:
        400: Invalid request parameters
        500: Search service error
    """
    # Parse colors if provided
    colors_list = None
    if colors:
        colors_list = [c.strip().upper() for c in colors.split(",")]

    client = SearchServiceClient()

    try:
        return await client.search(
            query=q,
            page=page,
            limit=limit,
            game_id=game_id,
            set_code=set_code,
            rarity=rarity,
            colors=colors_list,
            color_mode=color_mode,
            min_cmc=min_cmc,
            max_cmc=max_cmc,
            min_price=min_price,
            max_price=max_price,
            card_type=card_type,
            is_foil=is_foil,
            tenant_id=user.tenant_id,
            user_id=user.user_id,
        )
    finally:
        await client.close()


@router.post(
    "/search/suggest",
    response_model=SuggestResponse,
    tags=["Search"],
    summary="Get autocomplete suggestions",
)
async def suggest(
    request_data: SuggestRequest,
    user: AuthCurrentUser,
) -> dict:
    """Get autocomplete suggestions for card names.

    Returns top matching cards with basic info for dropdowns.

    Args:
        request_data: Suggest request with query and limit
        user: Authenticated user from JWT

    Returns:
        Suggestions with items (id, name, set_name, image_uri)

    Raises:
        400: Invalid request parameters
        500: Search service error
    """
    client = SearchServiceClient()

    try:
        return await client.suggest(
            query=request_data.query,
            limit=request_data.limit,
            game_id=request_data.game_id,
            tenant_id=user.tenant_id,
            user_id=user.user_id,
        )
    finally:
        await client.close()


@router.get(
    "/search/item/{item_id}",
    response_model=dict,
    tags=["Search"],
    summary="Get catalog item by ID",
)
async def get_item(
    item_id: str,
    user: AuthCurrentUser,
) -> dict:
    """Get a specific catalog item by ID.

    Args:
        item_id: Item UUID from catalog
        user: Authenticated user from JWT

    Returns:
        Catalog item data

    Raises:
        404: Item not found
        500: Search service error
    """
    from fastapi import HTTPException, status

    client = SearchServiceClient()

    try:
        result = await client.get_item(
            item_id=item_id,
            tenant_id=user.tenant_id,
            user_id=user.user_id,
        )

        if result is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Catalog item {item_id} not found",
            )

        return result
    finally:
        await client.close()


@router.get(
    "/search/sets",
    tags=["Search"],
    summary="Get all card sets",
)
async def get_sets(
    user: AuthCurrentUser,
    game_id: UUID | None = Query(None, description="Filter by game ID"),
) -> dict:
    """Get all available card sets with card counts.

    Args:
        user: Authenticated user from JWT
        game_id: Filter by game ID

    Returns:
        Sets response with items (set_id, set_name, card_count)

    Raises:
        500: Search service error
    """
    client = SearchServiceClient()

    try:
        return await client.get_sets(
            game_id=game_id,
            tenant_id=user.tenant_id,
            user_id=user.user_id,
        )
    finally:
        await client.close()


@router.get(
    "/search/rarities",
    tags=["Search"],
    summary="Get all rarities",
)
async def get_rarities(
    user: AuthCurrentUser,
    game_id: UUID | None = Query(None, description="Filter by game ID"),
) -> dict:
    """Get all available rarity values.

    Args:
        user: Authenticated user from JWT
        game_id: Filter by game ID

    Returns:
        Rarities response with items list

    Raises:
        500: Search service error
    """
    client = SearchServiceClient()

    try:
        return await client.get_rarities(
            game_id=game_id,
            tenant_id=user.tenant_id,
            user_id=user.user_id,
        )
    finally:
        await client.close()


@router.get(
    "/search/types",
    tags=["Search"],
    summary="Get all card types",
)
async def get_types(
    user: AuthCurrentUser,
    game_id: UUID | None = Query(None, description="Filter by game ID"),
) -> dict:
    """Get all available card types (Creature, Instant, etc.).

    Args:
        user: Authenticated user from JWT
        game_id: Filter by game ID

    Returns:
        Types response with items list

    Raises:
        500: Search service error
    """
    client = SearchServiceClient()

    try:
        return await client.get_types(
            game_id=game_id,
            tenant_id=user.tenant_id,
            user_id=user.user_id,
        )
    finally:
        await client.close()


@router.get(
    "/search/names",
    tags=["Search"],
    summary="Search unique card names",
)
async def search_unique_names(
    user: AuthCurrentUser,
    q: str = Query(..., min_length=1, max_length=200, description="Search query"),
    limit: int = Query(20, ge=1, le=50, description="Maximum results"),
    game_id: UUID | None = Query(None, description="Filter by game ID"),
) -> dict:
    """Search for unique card names (no duplicates).

    Returns card names grouped by canonical_name with:
    - name: The unique card name
    - print_count: How many different prints/sets exist
    - representative_id: ID of one card (for image preview)

    Use this for autocomplete where you want unique names,
    then use /search/versions to get all prints of a card.

    Args:
        user: Authenticated user from JWT
        q: Search query for card name
        limit: Maximum results (1-50)
        game_id: Filter by game ID

    Returns:
        Unique names response with items and total

    Raises:
        400: Invalid request parameters
        500: Search service error
    """
    client = SearchServiceClient()

    try:
        return await client.search_unique_names(
            query=q,
            limit=limit,
            game_id=game_id,
            tenant_id=user.tenant_id,
            user_id=user.user_id,
        )
    finally:
        await client.close()


@router.get(
    "/search/versions",
    tags=["Search"],
    summary="Get all versions of a card",
)
async def get_card_versions(
    user: AuthCurrentUser,
    name: str = Query(..., min_length=1, max_length=300, description="Exact card name"),
    game_id: UUID | None = Query(None, description="Filter by game ID"),
) -> dict:
    """Get all versions/prints of a specific card.

    Returns all cards matching the exact name, ordered by release date.
    Use this after selecting a card name from /search/names
    to let the user choose which specific print to add.

    Args:
        user: Authenticated user from JWT
        name: Exact card name to search
        game_id: Filter by game ID

    Returns:
        Card versions response with name, total, and versions list

    Raises:
        500: Search service error
    """
    client = SearchServiceClient()

    try:
        return await client.get_card_versions(
            name=name,
            game_id=game_id,
            tenant_id=user.tenant_id,
            user_id=user.user_id,
        )
    finally:
        await client.close()


@router.get(
    "/search/by-set",
    tags=["Search"],
    summary="Find card by set code and collector number",
)
async def find_by_set_and_number(
    user: AuthCurrentUser,
    set_code: str = Query(..., min_length=1, max_length=20, description="Set code (e.g., 'ONE', 'BRO')"),
    collector_number: str = Query(..., min_length=1, max_length=10, description="Collector number (e.g., '123')"),
    game_id: UUID | None = Query(None, description="Filter by game ID"),
) -> dict | None:
    """Find a specific card by set code and collector number.

    This is the most precise way to identify a card, as the combination
    of set_code + collector_number is unique.

    Use this for OCR-based matching where you have the set info from
    the bottom of the card.

    Args:
        user: Authenticated user from JWT
        set_code: Set code (e.g., "ONE", "BRO", "LAI-001")
        collector_number: Collector number (e.g., "123", "001")
        game_id: Filter by game ID

    Returns:
        Catalog item data or None if not found

    Raises:
        500: Search service error
    """
    client = SearchServiceClient()

    try:
        return await client.find_by_set_and_number(
            set_code=set_code,
            collector_number=collector_number,
            game_id=game_id,
            tenant_id=user.tenant_id,
            user_id=user.user_id,
        )
    finally:
        await client.close()


@router.get(
    "/search/health",
    tags=["Search"],
    summary="Search service health check",
)
async def search_health() -> dict:
    """Check Search Service health.

    Returns:
        Health status with status, service, version, timestamp

    Raises:
        503: Search service unavailable
    """
    client = SearchServiceClient()

    try:
        return await client.health_check()
    finally:
        await client.close()


@router.get(
    "/search/semantic",
    tags=["Search"],
    summary="Semantic search on full card catalog",
)
async def search_semantic_global(
    user: AuthCurrentUser,
    q: str = Query(..., min_length=1, max_length=500, description="Natural language query"),
    limit: int = Query(20, ge=1, le=100, description="Maximum results"),
    game_id: UUID | None = Query(None, description="Filter by game ID"),
    min_similarity: float = Query(0.5, ge=0.0, le=1.0, description="Minimum similarity threshold"),
) -> dict:
    """Semantic search on the full card catalog using vector embeddings.

    Args:
        user: Authenticated user from JWT
        q: Natural language query (e.g. "red creatures with haste")
        limit: Maximum number of results (default: 20)
        game_id: Optional game filter
        min_similarity: Minimum similarity threshold (default: 0.5)

    Returns:
        Dict with query, results (catalog cards with similarity), total, metadata
    """
    from fastapi import HTTPException, status

    vector_client = VectorServiceClient()

    try:
        try:
            vector_response = await vector_client.semantic_search(
                query=q,
                limit=limit,
                game_id=game_id,
                min_similarity=min_similarity,
            )
        except Exception as e:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=f"Vector service unavailable: {str(e)}",
            )

        vector_items = vector_response.get("items", [])

        results = [
            {
                "id": item.get("id"),
                "canonical_name": item.get("canonical_name"),
                "set_code": item.get("set_code"),
                "collector_number": item.get("collector_number"),
                "rarity": item.get("rarity"),
                "type_line": item.get("type_line"),
                "mana_cost": item.get("mana_cost"),
                "image_uri": item.get("image_uri"),
                "similarity": item.get("similarity"),
            }
            for item in vector_items
        ]

        return {
            "query": q,
            "results": results,
            "total": len(results),
            "metadata": {
                "search_type": "semantic_global",
            },
        }
    finally:
        await vector_client.close()


@router.get(
    "/search/my-collection",
    tags=["Search"],
    summary="Semantic search within user's own collection",
)
async def search_my_collection(
    user: AuthCurrentUser,
    q: str = Query(..., min_length=1, max_length=500, description="Natural language query"),
    limit: int = Query(20, ge=1, le=100, description="Maximum results"),
    game_id: UUID | None = Query(None, description="Filter by game ID"),
    min_similarity: float = Query(0.5, ge=0.0, le=1.0, description="Minimum similarity threshold"),
) -> dict:
    """Semantic search within the user's personal collection.

    Uses vector embeddings to find cards matching the natural language query,
    then filters to only return cards the user actually owns. Each result
    includes all printings (different sets) the user has of that card.

    Args:
        user: Authenticated user from JWT
        q: Natural language query (e.g. "red cards that deal damage")
        limit: Maximum number of results (default: 20)
        game_id: Optional game filter
        min_similarity: Minimum similarity threshold (default: 0.5)

    Returns:
        Dict with query, results (only owned cards with all their printings), total, metadata
    """
    from fastapi import HTTPException, status

    vector_client = VectorServiceClient()
    library_client = LibraryServiceClient()

    try:
        # 1. Get the user's catalog_item_ids first
        catalog_item_ids = await library_client.get_collection_catalog_ids(
            tenant_id=user.tenant_id,
            user_id=user.user_id,
        )

        if not catalog_item_ids:
            return {
                "query": q,
                "results": [],
                "total": 0,
                "metadata": {"search_type": "semantic_collection"},
            }

        # 2. Semantic search ONLY within the user's catalog items
        try:
            vector_response = await vector_client.semantic_search_in_collection(
                query=q,
                catalog_item_ids=catalog_item_ids,
                limit=limit,
                game_id=game_id,
                min_similarity=min_similarity,
            )
        except Exception as e:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=f"Vector service unavailable: {str(e)}",
            )

        vector_items = vector_response.get("items", [])

        if not vector_items:
            return {
                "query": q,
                "results": [],
                "total": 0,
                "metadata": {"search_type": "semantic_collection"},
            }

        canonical_names = list(dict.fromkeys(
            item["canonical_name"] for item in vector_items
        ))

        # 3. Get user's library items for these canonical names (printings + metadata)
        library_response = await library_client.get_items_by_canonical_names(
            canonical_names=canonical_names,
            tenant_id=user.tenant_id,
            user_id=user.user_id,
        )

        user_items = library_response.get("items", [])

        # 4. Group user items by canonical_name
        user_cards_map: dict[str, list[dict]] = {}
        for item in user_items:
            canonical = item["canonical_name"]
            if canonical not in user_cards_map:
                user_cards_map[canonical] = []
            user_cards_map[canonical].append(item)

        # 5. Combine vector results with user's printings (preserve similarity order)
        results = []
        seen_canonicals: set[str] = set()
        for vector_item in vector_items:
            canonical = vector_item["canonical_name"]

            if canonical in seen_canonicals:
                continue
            seen_canonicals.add(canonical)

            user_printings = user_cards_map.get(canonical, [])

            results.append({
                "canonical_name": canonical,
                "similarity": vector_item.get("similarity"),
                "type_line": vector_item.get("type_line"),
                "mana_cost": vector_item.get("mana_cost"),
                "colors": vector_item.get("colors", []),
                "oracle_text": vector_item.get("oracle_text"),
                "printings": [
                    {
                        "id": p["id"],
                        "set_code": p["set_code"],
                        "set_name": p["set_name"],
                        "collector_number": p["collector_number"],
                        "rarity": p["rarity"],
                        "quantity": p["quantity"],
                        "condition": p["condition"],
                        "is_foil": p["is_foil"],
                        "location_id": p.get("location_id"),
                        "location_name": p.get("location_name"),
                        "deck_id": p.get("deck_id"),
                        "deck_name": p.get("deck_name"),
                        "image_uri": p.get("image_uri"),
                    }
                    for p in user_printings
                ],
                "total_quantity": sum(p["quantity"] for p in user_printings),
                "total_printings": len(user_printings),
            })

            if len(results) >= limit:
                break

        return {
            "query": q,
            "results": results,
            "total": len(results),
            "metadata": {
                "search_type": "semantic_collection",
            },
        }
    finally:
        await vector_client.close()
        await library_client.close()


__all__ = ["router"]

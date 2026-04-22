"""Search proxy routes for BFF API Gateway.

Proxies requests to the Search Service while propagating
tenant/user context from JWT authentication.
"""

import asyncio
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Body, Depends, Query, Request
from pydantic import BaseModel, Field
from structlog import get_logger

from sqlalchemy import text

from bff_service.api.dependencies import CurrentUser, AuthCurrentUser
from bff_service.db import get_async_session
from bff_service.services.search_client import SearchServiceClient
from bff_service.services.vector_client import VectorServiceClient
from bff_service.services.library_client import LibraryServiceClient
from bff_service.services.query_parser import parse_search_query, ParsedQuery

logger = get_logger(__name__)
router = APIRouter()

# Hybrid search weights
HYBRID_WEIGHT_FULLTEXT = 0.6
HYBRID_WEIGHT_SEMANTIC = 0.4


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

    items: list[dict[str, Any]] = Field(default_factory=list)
    total: int = 0
    page: int = 1
    limit: int = 50
    has_next: bool = False
    query: str = ""


class SuggestResponse(BaseModel):
    """Response schema for autocomplete suggestions."""

    items: list[dict[str, Any]] = Field(default_factory=list)
    query: str = ""


class MetadataResponse(BaseModel):
    """Response schema for metadata endpoints."""

    items: list[dict[str, Any]] | list[str] = Field(default_factory=list)


class HybridSearchRequest(BaseModel):
    """Request schema for hybrid search (full-text + semantic)."""

    query: str = Field(..., min_length=1, max_length=500, description="Search query")
    limit: int = Field(20, ge=1, le=100, description="Results per page")
    game_id: UUID | None = Field(None, description="Filter by game ID")
    min_similarity: float = Field(0.3, ge=0.0, le=1.0, description="Minimum semantic similarity")
    fulltext_weight: float = Field(0.6, ge=0.0, le=1.0, description="Weight for full-text results")
    semantic_weight: float = Field(0.4, ge=0.0, le=1.0, description="Weight for semantic results")
    # Filtros explícitos (opcionales, se combinan con los extraídos del query)
    colors: list[str] | None = Field(None, description="Color filter (W,U,B,R,G,C)")
    color_mode: str = Field("include", description="Color mode: exact, include, any")
    card_type: str | None = Field(None, description="Filter by card type")
    min_cmc: float | None = Field(None, ge=0, le=20, description="Minimum CMC")
    max_cmc: float | None = Field(None, ge=0, le=20, description="Maximum CMC")
    format_name: str | None = Field(None, description="Filter by format (standard, modern, etc.)")
    game_code: str | None = Field(None, description="Game code para query parser (mtg, lairen). Default: mtg")


class HybridSearchResult(BaseModel):
    """Single result in hybrid search response."""

    id: str | None = None
    canonical_name: str
    set_code: str | None = None
    collector_number: str | None = None
    rarity: str | None = None
    type_line: str | None = None
    mana_cost: str | None = None
    image_uri: str | None = None
    oracle_text: str | None = None
    colors: list[str] | None = None
    cmc: float | None = None
    legalities: dict[str, str] | None = None
    hybrid_score: float = Field(..., description="Combined score (0-1)")
    fulltext_score: float | None = Field(None, description="Normalized full-text score (0-1)")
    semantic_score: float | None = Field(None, description="Semantic similarity (0-1)")
    source: str = Field("hybrid", description="Source: fulltext, semantic, or hybrid")


class HybridSearchResponse(BaseModel):
    """Response schema for hybrid search."""

    query: str = ""
    semantic_query: str = ""  # Query limpia después de extraer filtros
    results: list[HybridSearchResult] = Field(default_factory=list)
    total: int = 0
    metadata: dict[str, Any] = Field(default_factory=dict)
    parsed_filters: dict[str, Any] = Field(default_factory=dict)  # Filtros extraídos del query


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
) -> dict[str, Any]:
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
) -> dict[str, Any]:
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
) -> dict[str, Any]:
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
) -> dict[str, Any]:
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
) -> dict[str, Any]:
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
) -> dict[str, Any]:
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
) -> dict[str, Any]:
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
) -> dict[str, Any]:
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
) -> dict[str, Any]:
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
) -> dict[str, Any] | None:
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
async def search_health() -> dict[str, Any]:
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
) -> dict[str, Any]:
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


@router.post(
    "/search/hybrid",
    response_model=HybridSearchResponse,
    tags=["Search"],
    summary="Hybrid search combining full-text and semantic",
)
async def search_hybrid(
    request_data: HybridSearchRequest,
    user: AuthCurrentUser,
) -> dict[str, Any]:
    """Hybrid search combining full-text and semantic search with score fusion.

    Executes both searches in parallel, normalizes scores, and combines them
    using configurable weights (default: 0.6 fulltext + 0.4 semantic).

    The query is parsed to extract filters (colors, card type, format, etc.)
    which are then applied to both search services for better precision.

    Args:
        request_data: Hybrid search request with query, limit, weights, and optional filters
        user: Authenticated user from JWT

    Returns:
        Hybrid search response with combined results sorted by hybrid_score

    Raises:
        400: Invalid request parameters
        500: Search/Vector service error
    """
    from fastapi import HTTPException, status

    # 1. Parse query to extract filters (game-aware)
    parsed: ParsedQuery = parse_search_query(
        request_data.query,
        game_code=request_data.game_code or "mtg",
    )

    # 1b. Resolver game_code → game_id si el cliente envió solo game_code.
    # Explicit game_id siempre tiene precedencia.
    effective_game_id: UUID | None = request_data.game_id
    if effective_game_id is None and request_data.game_code:
        async with get_async_session() as session:
            row = (await session.execute(
                text("SELECT id FROM game WHERE code = :code AND is_active = true"),
                {"code": request_data.game_code},
            )).fetchone()
            if row:
                effective_game_id = row.id

    # 2. Merge extracted filters with explicit filters from request
    # Explicit filters take precedence over parsed filters
    effective_filters: dict[str, Any] = {}

    # Colors
    if request_data.colors:
        effective_filters["colors"] = request_data.colors
        effective_filters["color_mode"] = request_data.color_mode
    elif parsed.filters.get("colors"):
        effective_filters["colors"] = parsed.filters["colors"]
        effective_filters["color_mode"] = "include"

    # Card type
    if request_data.card_type:
        effective_filters["card_type"] = request_data.card_type
    elif parsed.filters.get("card_type"):
        effective_filters["card_type"] = parsed.filters["card_type"]

    # CMC
    if request_data.min_cmc is not None:
        effective_filters["min_cmc"] = request_data.min_cmc
    elif parsed.filters.get("min_cmc") is not None:
        effective_filters["min_cmc"] = parsed.filters["min_cmc"]

    if request_data.max_cmc is not None:
        effective_filters["max_cmc"] = request_data.max_cmc
    elif parsed.filters.get("max_cmc") is not None:
        effective_filters["max_cmc"] = parsed.filters["max_cmc"]

    # Format (stored as 'format' in parsed, but request uses 'format_name')
    if request_data.format_name:
        effective_filters["format"] = request_data.format_name
    elif parsed.filters.get("format"):
        effective_filters["format"] = parsed.filters["format"]

    # Keywords
    if parsed.filters.get("keywords"):
        effective_filters["keywords"] = parsed.filters["keywords"]

    # Subtype/tribu (Lairen) — DRAGON, PIRATA, MAGO, etc.
    if parsed.filters.get("subtype"):
        effective_filters["subtype"] = parsed.filters["subtype"]

    # Use semantic query for embedding search (cleaner, without filter words)
    semantic_query = parsed.semantic_query if parsed.semantic_query else request_data.query
    # Append keywords to semantic query for better embedding match
    if effective_filters.get("keywords"):
        keyword_str = " ".join(effective_filters["keywords"])
        semantic_query = f"{semantic_query} {keyword_str}".strip()
    # Use original query for full-text search (better for exact name matching)
    fulltext_query = request_data.query

    logger.debug(
        "hybrid_search_parsed",
        original_query=request_data.query,
        semantic_query=semantic_query,
        query_type=parsed.query_type,
        filters=effective_filters,
    )

    search_client = SearchServiceClient()
    vector_client = VectorServiceClient()

    try:
        # 3. Execute both searches in parallel (fetch more than needed for dedup)
        fetch_limit = request_data.limit * 3

        # Build full-text search with filters
        fulltext_task = search_client.search(
            query=fulltext_query,
            page=1,
            limit=fetch_limit,
            game_id=effective_game_id,
            colors=effective_filters.get("colors"),
            color_mode=effective_filters.get("color_mode", "include"),
            card_type=effective_filters.get("card_type"),
            min_cmc=effective_filters.get("min_cmc"),
            max_cmc=effective_filters.get("max_cmc"),
            legal_in=[effective_filters["format"]] if effective_filters.get("format") else None,
            tenant_id=user.tenant_id,
            user_id=user.user_id,
        )

        # Semantic search - use clean semantic query with filters
        semantic_task = vector_client.semantic_search(
            query=semantic_query,
            limit=fetch_limit,
            game_id=effective_game_id,
            min_similarity=request_data.min_similarity,
            colors=effective_filters.get("colors"),
            color_mode=effective_filters.get("color_mode", "include"),
            card_type=effective_filters.get("card_type"),
            min_cmc=effective_filters.get("min_cmc"),
            max_cmc=effective_filters.get("max_cmc"),
            legal_in=[effective_filters["format"]] if effective_filters.get("format") else None,
            subtype=effective_filters.get("subtype"),
        )

        try:
            fulltext_response, semantic_response = await asyncio.gather(
                fulltext_task, semantic_task, return_exceptions=False
            )
        except Exception as e:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=f"Search service unavailable: {str(e)}",
            )

        # 4. Process and normalize scores
        fulltext_items = fulltext_response.get("items", [])
        semantic_items = semantic_response.get("items", [])

        # Build maps by canonical_name for deduplication
        # Full-text: assign score based on position (earlier = higher)
        fulltext_map: dict[str, dict[str, Any]] = {}
        total_ft = len(fulltext_items)

        for idx, item in enumerate(fulltext_items):
            canonical = item.get("canonical_name") or item.get("name")
            if not canonical:
                continue
            # Assign score based on position: 1st result = 0.9, last = 0.5
            if total_ft > 1:
                normalized_score = 0.9 - (0.4 * idx / (total_ft - 1))
            else:
                normalized_score = 0.9
            fulltext_map[canonical] = {
                **item,
                "normalized_score": normalized_score,
            }

        # Semantic: similarity is already 0-1
        semantic_map: dict[str, dict[str, Any]] = {}
        for item in semantic_items:
            canonical = item.get("canonical_name")
            if not canonical:
                continue
            semantic_map[canonical] = {
                **item,
                "normalized_score": item.get("similarity", 0.0),
            }

        # 5. Combine scores with weights (adjusted by query type)
        ft_weight = request_data.fulltext_weight
        sem_weight = request_data.semantic_weight

        # Adjust weights based on query type
        if parsed.query_type == "exact_name":
            # Exact name search: prioritize full-text
            ft_weight, sem_weight = 0.8, 0.2
        elif parsed.query_type == "mechanic":
            # Mechanic search: prioritize semantic
            ft_weight, sem_weight = 0.4, 0.6

        combined_results: dict[str, HybridSearchResult] = {}

        def _build_result(item: dict, canonical: str, ft_score: float,
                          sem_score: float, source: str, hybrid_score: float) -> HybridSearchResult:
            return HybridSearchResult(
                id=item.get("id"),
                canonical_name=canonical,
                set_code=item.get("set_code"),
                collector_number=item.get("collector_number"),
                rarity=item.get("rarity"),
                type_line=item.get("type_line"),
                mana_cost=item.get("mana_cost"),
                image_uri=item.get("image_uri"),
                oracle_text=item.get("oracle_text"),
                colors=item.get("colors"),
                cmc=item.get("cmc"),
                legalities=item.get("legalities") or item.get("attributes", {}).get("legalities"),
                hybrid_score=round(hybrid_score, 4),
                fulltext_score=round(ft_score, 4) if ft_score > 0 else None,
                semantic_score=round(sem_score, 4) if sem_score > 0 else None,
                source=source,
            )

        # Resultados solo de una fuente usan un piso mínimo de 0.7x su score
        # para no quedar artificialmente por debajo de resultados híbridos débiles.
        SINGLE_SOURCE_FLOOR = 0.7

        # Add full-text results
        for canonical, item in fulltext_map.items():
            ft_score = item.get("normalized_score", 0.0)
            sem_score = semantic_map.get(canonical, {}).get("normalized_score", 0.0)

            if canonical in semantic_map:
                hybrid_score = ft_weight * ft_score + sem_weight * sem_score
                source = "hybrid"
            else:
                hybrid_score = max(ft_score * ft_weight, ft_score * SINGLE_SOURCE_FLOOR)
                source = "fulltext"

            combined_results[canonical] = _build_result(
                item, canonical, ft_score, sem_score, source, hybrid_score,
            )

        # Add semantic-only results
        for canonical, item in semantic_map.items():
            if canonical in combined_results:
                continue

            sem_score = item.get("normalized_score", 0.0)
            hybrid_score = max(sem_score * sem_weight, sem_score * SINGLE_SOURCE_FLOOR)

            combined_results[canonical] = _build_result(
                item, canonical, 0.0, sem_score, "semantic", hybrid_score,
            )

        # 6. Apply filter-based re-ranking boost
        if effective_filters:
            combined_results = _apply_filter_boost(
                combined_results, effective_filters
            )

        # 7. Sort by hybrid_score and limit
        sorted_results = sorted(
            combined_results.values(),
            key=lambda r: r.hybrid_score,
            reverse=True,
        )[:request_data.limit]

        # 8. Build response
        return {
            "query": request_data.query,
            "semantic_query": semantic_query,
            "results": sorted_results,
            "total": len(sorted_results),
            "metadata": {
                "search_type": "hybrid",
                "query_type": parsed.query_type,
                "fulltext_count": len(fulltext_items),
                "semantic_count": len(semantic_items),
                "fulltext_weight": ft_weight,
                "semantic_weight": sem_weight,
                "filter_boost_applied": bool(effective_filters),
            },
            "parsed_filters": effective_filters,
        }
    finally:
        await search_client.close()
        await vector_client.close()


def _apply_filter_boost(
    results: dict[str, HybridSearchResult],
    filters: dict[str, Any],
) -> dict[str, HybridSearchResult]:
    """Apply score boost to results that match extracted filters.

    Boosts cartas que matchean tipo (+0.12) y rango de CMC (+0.08).
    Usa el campo cmc real del resultado en vez de contar símbolos de mana.
    """
    for canonical, result in results.items():
        boost = 0.0

        # Card type match boost
        if filters.get("card_type") and result.type_line:
            requested_type = filters["card_type"].lower()
            if requested_type in result.type_line.lower():
                boost += 0.12

        # CMC range match boost (usa cmc real, no count de símbolos)
        if filters.get("min_cmc") is not None or filters.get("max_cmc") is not None:
            cmc = result.cmc
            if cmc is not None:
                in_range = True
                if filters.get("min_cmc") is not None and cmc < filters["min_cmc"]:
                    in_range = False
                if filters.get("max_cmc") is not None and cmc > filters["max_cmc"]:
                    in_range = False
                if in_range:
                    boost += 0.08

        # Apply boost (capped at 1.0)
        if boost > 0:
            result.hybrid_score = min(1.0, result.hybrid_score + boost)

    return results


@router.get(
    "/search/hybrid",
    response_model=HybridSearchResponse,
    tags=["Search"],
    summary="Hybrid search via GET (for URL sharing)",
)
async def search_hybrid_get(
    user: AuthCurrentUser,
    q: str = Query(..., min_length=1, max_length=500, description="Search query"),
    limit: int = Query(20, ge=1, le=100, description="Maximum results"),
    game_id: UUID | None = Query(None, description="Filter by game ID"),
    min_similarity: float = Query(0.3, ge=0.0, le=1.0, description="Minimum semantic similarity"),
    fulltext_weight: float = Query(0.6, ge=0.0, le=1.0, description="Weight for full-text"),
    semantic_weight: float = Query(0.4, ge=0.0, le=1.0, description="Weight for semantic"),
    colors: str | None = Query(None, description="Colors: W,U,B,R,G,C (comma-separated)"),
    color_mode: str = Query("include", description="Color mode: exact, include, any"),
    card_type: str | None = Query(None, description="Filter by card type"),
    min_cmc: float | None = Query(None, ge=0, le=20, description="Minimum CMC"),
    max_cmc: float | None = Query(None, ge=0, le=20, description="Maximum CMC"),
    format_name: str | None = Query(None, description="Filter by format"),
) -> dict[str, Any]:
    """Hybrid search via GET for URL sharing.

    All parameters from POST /search/hybrid are available as query parameters.

    Args:
        user: Authenticated user from JWT
        q: Search query
        limit: Maximum results
        game_id: Filter by game ID
        min_similarity: Minimum semantic similarity
        fulltext_weight: Weight for full-text results
        semantic_weight: Weight for semantic results
        colors: Color filter (comma-separated)
        color_mode: Color matching mode
        card_type: Filter by card type
        min_cmc: Minimum converted mana cost
        max_cmc: Maximum converted mana cost
        format_name: Filter by format (standard, modern, etc.)

    Returns:
        Hybrid search response with combined results
    """
    # Parse colors if provided
    colors_list = None
    if colors:
        colors_list = [c.strip().upper() for c in colors.split(",")]

    request_data = HybridSearchRequest(
        query=q,
        limit=limit,
        game_id=game_id,
        min_similarity=min_similarity,
        fulltext_weight=fulltext_weight,
        semantic_weight=semantic_weight,
        colors=colors_list,
        color_mode=color_mode,
        card_type=card_type,
        min_cmc=min_cmc,
        max_cmc=max_cmc,
        format_name=format_name,
    )
    return await search_hybrid(request_data, user)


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
) -> dict[str, Any]:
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
        user_cards_map: dict[str, list[dict[str, Any]]] = {}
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

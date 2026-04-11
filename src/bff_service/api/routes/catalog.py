"""Catalog proxy routes for BFF API Gateway.

Proxies requests to the Catalog Service while propagating
tenant/user context from JWT authentication.
"""

from typing import Annotated

from fastapi import APIRouter, Body, Depends, Query, Request
from pydantic import BaseModel, Field

from bff_service.api.dependencies import CurrentUser, AuthCurrentUser
from bff_service.services.catalog_client import CatalogServiceClient

router = APIRouter()


# ================================================================================
# Request/Response Schemas
# ================================================================================


class CardSearchResponse(BaseModel):
    """Response schema for card search results."""

    id: str
    canonical_name: str
    set_code: str | None = None
    collector_number: str | None = None
    rarity: str | None = None
    type_line: str | None = None
    image_uri: str | None = None

    model_config = {"from_attributes": True}


class CardResolveResponse(BaseModel):
    """Response schema for card resolution results."""

    found: bool
    candidates: list[dict] = Field(default_factory=list)


class ImportCatalogResponse(BaseModel):
    """Response schema for catalog import results."""

    status: str
    created: int = 0
    updated: int = 0
    errors: int = 0
    total_processed: int = 0
    message: str | None = None


class ResolveCardRequest(BaseModel):
    """Request schema for resolving a card from text."""

    raw_text: str = Field(..., description="Raw card text (e.g., 'Lightning Bolt')")
    set_code: str | None = Field(None, description="Optional set code filter")


# ================================================================================
# Endpoints
# ================================================================================


@router.get(
    "/catalog/cards",
    response_model=list[CardSearchResponse],
    tags=["Catalog"],
    summary="Search cards in catalog",
)
async def search_cards(
    user: AuthCurrentUser,
    name: str | None = Query(None, description="Card name or partial name"),
    set_code: str | None = Query(None, description="Filter by set code"),
    game_code: str | None = Query(None, description="Filter by game code (mtg, lairen)"),
    limit: int = Query(10, ge=1, le=100, description="Maximum results"),
) -> list[dict]:
    """Search for cards in the catalog.

    Uses fuzzy search to find matching cards by name.
    Can filter by set code, game code, and limit results.

    Args:
        user: Authenticated user from JWT
        name: Card name to search for
        set_code: Optional set code filter
        game_code: Optional game code filter (mtg, lairen)
        limit: Maximum number of results (1-100)

    Returns:
        List of matching cards

    Raises:
        500: Catalog service error
    """
    client = CatalogServiceClient()

    try:
        results = await client.search_cards(
            name=name,
            set_code=set_code,
            game_code=game_code,
            limit=limit,
            tenant_id=user.tenant_id,
            user_id=user.user_id,
        )
        return results
    finally:
        await client.close()


@router.get(
    "/catalog/cards/{card_id}",
    response_model=dict,
    tags=["Catalog"],
    summary="Get card by ID",
)
async def get_card(
    card_id: str,
    user: AuthCurrentUser,
) -> dict | None:
    """Get a specific card by its ID.

    Args:
        card_id: Card UUID from catalog
        user: Authenticated user from JWT

    Returns:
        Card data or None if not found

    Raises:
        404: Card not found
        500: Catalog service error
    """
    client = CatalogServiceClient()

    try:
        return await client.get_card_by_id(
            card_id=card_id,
            tenant_id=user.tenant_id,
            user_id=user.user_id,
        )
    finally:
        await client.close()


@router.post(
    "/catalog/resolve",
    response_model=CardResolveResponse,
    tags=["Catalog"],
    summary="Resolve card from text",
)
async def resolve_card(
    request_data: ResolveCardRequest,
    user: AuthCurrentUser,
) -> dict:
    """Resolve a card from raw text.

    Useful for OCR results or user input normalization.
    Returns matching candidates from the catalog.

    Args:
        request_data: Request data with raw_text and optional set_code
        user: Authenticated user from JWT

    Returns:
        Resolution result with candidates

    Raises:
        500: Catalog service error
    """
    client = CatalogServiceClient()

    try:
        return await client.resolve_card(
            raw_text=request_data.raw_text,
            set_code=request_data.set_code,
            tenant_id=user.tenant_id,
            user_id=user.user_id,
        )
    finally:
        await client.close()


@router.post(
    "/catalog/import",
    response_model=ImportCatalogResponse,
    tags=["Catalog"],
    summary="Import catalog from external source",
)
async def import_catalog(
    user: AuthCurrentUser,
    game_code: str = "mtg",
    full_import: bool = True,
) -> dict:
    """Import catalog data from external source (Scryfall).

    **Warning:** This operation can take 5-10 minutes for full import.

    Args:
        user: Authenticated user from JWT
        game_code: Game code (only "mtg" supported)
        full_import: Full import or incremental

    Returns:
        Import statistics

    Raises:
        400: Invalid game code
        500: Catalog service error
    """
    client = CatalogServiceClient()

    try:
        return await client.import_catalog(
            game_code=game_code,
            full_import=full_import,
            tenant_id=user.tenant_id,
            user_id=user.user_id,
        )
    finally:
        await client.close()


@router.get(
    "/catalog/health",
    tags=["Catalog"],
    summary="Catalog service health check",
)
async def catalog_health() -> dict:
    """Check Catalog Service health.

    Returns:
        Health status

    Raises:
        503: Catalog service unavailable
    """
    client = CatalogServiceClient()

    try:
        return await client.health_check()
    finally:
        await client.close()


__all__ = ["router"]

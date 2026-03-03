"""Deck proxy routes for BFF API Gateway.

Proxies requests to the Library Service for deck management.
"""

import logging
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Body, Depends, Query, Request, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from structlog import get_logger

from bff_service.api.dependencies import CurrentUser, AuthCurrentUser
from bff_service.services.library_client import LibraryServiceClient
from bff_service.services.base_client import (
    ServiceClientError,
    NotFoundError,
    InternalServiceError,
)

logger = get_logger(__name__)
router = APIRouter()


# ================================================================================
# Request/Response Schemas
# ================================================================================


class DeckCreateRequest(BaseModel):
    """Request schema for creating a deck."""

    name: str = Field(..., min_length=1, max_length=200, description="Deck name")
    game_id: UUID = Field(..., description="Game UUID (MTG, Pokémon, etc.)")
    format_id: UUID | None = Field(None, description="Format UUID (Standard, Modern, etc.)")
    description: str | None = Field(None, description="Deck description")
    location_id: UUID | None = Field(None, description="Location where deck is stored")
    commander_id: UUID | None = Field(None, description="Commander card ID (for Commander format)")


class DeckUpdateRequest(BaseModel):
    """Request schema for updating a deck."""

    name: str | None = Field(None, min_length=1, max_length=200, description="Deck name")
    description: str | None = Field(None, description="Deck description")
    location_id: UUID | None = Field(None, description="Location where deck is stored")
    format_id: UUID | None = Field(None, description="Format UUID")
    is_archived: bool | None = Field(None, description="Archive/unarchive deck")
    commander_id: UUID | None = Field(None, description="Commander card ID (for Commander format)")


# ================================================================================
# Endpoints
# ================================================================================


@router.post(
    "/decks",
    response_model=dict,
    tags=["Decks"],
    summary="Create a new deck",
)
async def create_deck(
    request_data: DeckCreateRequest,
    user: AuthCurrentUser,
) -> dict:
    """Create a new deck.

    Args:
        request_data: Deck creation request
        user: Authenticated user from JWT

    Returns:
        Created deck data

    Raises:
        400: Invalid request parameters
        500: Library service error
    """
    client = LibraryServiceClient()

    try:
        return await client.create_deck(
            name=request_data.name,
            game_id=request_data.game_id,
            format_id=request_data.format_id,
            description=request_data.description,
            location_id=request_data.location_id,
            commander_id=request_data.commander_id,
            tenant_id=user.tenant_id,
            user_id=user.user_id,
        )
    finally:
        await client.close()


@router.get(
    "/decks",
    response_model=dict,
    tags=["Decks"],
    summary="List all decks",
)
async def list_decks(
    user: AuthCurrentUser,
    game_id: UUID | None = Query(None, description="Filter by game ID"),
    format_id: UUID | None = Query(None, description="Filter by format ID"),
    location_id: UUID | None = Query(None, description="Filter by location/container ID"),
    include_archived: bool = Query(False, description="Include archived decks"),
) -> dict:
    """List all decks for the user.

    Args:
        user: Authenticated user from JWT
        game_id: Filter by game
        format_id: Filter by format
        location_id: Filter by location/container
        include_archived: Include archived decks

    Returns:
        List of decks with total count

    Raises:
        500: Library service error
    """
    client = LibraryServiceClient()

    try:
        return await client.list_decks(
            game_id=game_id,
            format_id=format_id,
            location_id=location_id,
            include_archived=include_archived,
            tenant_id=user.tenant_id,
            user_id=user.user_id,
        )
    finally:
        await client.close()


@router.get(
    "/decks/{deck_id}",
    response_model=dict,
    tags=["Decks"],
    summary="Get deck by ID",
)
async def get_deck(
    deck_id: UUID,
    user: AuthCurrentUser,
) -> dict:
    """Get a specific deck by ID.

    Args:
        deck_id: Deck UUID
        user: Authenticated user from JWT

    Returns:
        Deck data

    Raises:
        404: Deck not found
        500: Library service error
    """
    client = LibraryServiceClient()

    try:
        return await client.get_deck(
            deck_id=deck_id,
            tenant_id=user.tenant_id,
            user_id=user.user_id,
        )
    finally:
        await client.close()


@router.patch(
    "/decks/{deck_id}",
    response_model=dict,
    tags=["Decks"],
    summary="Update deck",
)
async def update_deck(
    deck_id: UUID,
    request_data: DeckUpdateRequest,
    user: AuthCurrentUser,
) -> dict:
    """Update a deck.

    Args:
        deck_id: Deck UUID
        request_data: Update request
        user: Authenticated user from JWT

    Returns:
        Updated deck data

    Raises:
        404: Deck not found
        400: Invalid request parameters
        500: Library service error
    """
    client = LibraryServiceClient()

    # Only include fields that were explicitly set in the request
    # This distinguishes "not sent" from "sent as null"
    provided = request_data.model_dump(exclude_unset=True)

    try:
        return await client.update_deck(
            deck_id=deck_id,
            name=provided.get("name", ...),
            description=provided.get("description", ...),
            location_id=provided.get("location_id", ...),
            format_id=provided.get("format_id", ...),
            is_archived=provided.get("is_archived", ...),
            commander_id=provided.get("commander_id", ...),
            tenant_id=user.tenant_id,
            user_id=user.user_id,
        )
    finally:
        await client.close()


@router.delete(
    "/decks/{deck_id}",
    status_code=204,
    tags=["Decks"],
    summary="Delete deck",
)
async def delete_deck(
    deck_id: UUID,
    user: AuthCurrentUser,
) -> None:
    """Delete a deck.

    Note: Cards in the deck will be unassigned (deck_id set to NULL).

    Args:
        deck_id: Deck UUID
        user: Authenticated user from JWT

    Raises:
        404: Deck not found
        500: Library service error
    """
    client = LibraryServiceClient()

    try:
        await client.delete_deck(
            deck_id=deck_id,
            tenant_id=user.tenant_id,
            user_id=user.user_id,
        )
    finally:
        await client.close()


@router.get(
    "/decks/{deck_id}/items",
    response_model=dict,
    tags=["Decks"],
    summary="Get deck items",
)
async def get_deck_items(
    deck_id: UUID,
    user: AuthCurrentUser,
    page: int = Query(1, ge=1, description="Page number"),
    limit: int = Query(50, ge=1, le=100, description="Items per page"),
) -> dict:
    """Get items in a deck.

    Args:
        deck_id: Deck UUID
        user: Authenticated user from JWT
        page: Page number
        limit: Items per page

    Returns:
        Paginated list of items in deck

    Raises:
        404: Deck not found
        500: Library service error
    """
    client = LibraryServiceClient()

    try:
        return await client.get_deck_items(
            deck_id=deck_id,
            page=page,
            limit=limit,
            tenant_id=user.tenant_id,
            user_id=user.user_id,
        )
    finally:
        await client.close()


@router.get(
    "/decks/{deck_id}/stats",
    response_model=dict,
    tags=["Decks"],
    summary="Get deck statistics",
)
async def get_deck_stats(
    deck_id: UUID,
    user: AuthCurrentUser,
) -> dict:
    """Get statistics for a deck.

    Args:
        deck_id: Deck UUID
        user: Authenticated user from JWT

    Returns:
        Deck statistics (card_count, item_count, etc.)

    Raises:
        404: Deck not found
        500: Library service error
    """
    client = LibraryServiceClient()

    try:
        return await client.get_deck_stats(
            deck_id=deck_id,
            tenant_id=user.tenant_id,
            user_id=user.user_id,
        )
    finally:
        await client.close()


# ================================================================================
# Deckbuilder Endpoints
# ================================================================================


@router.post(
    "/decks/{deck_id}/validate",
    response_model=dict,
    tags=["Decks"],
    summary="Validate deck against format rules",
)
async def validate_deck(
    deck_id: UUID,
    user: AuthCurrentUser,
    format_name: str | None = Query(None, description="Format to validate against"),
) -> dict:
    """Validate a deck against format rules.

    Checks deck size, card copies, banned/restricted lists.

    Args:
        deck_id: Deck UUID
        user: Authenticated user from JWT
        format_name: Format to validate against (uses deck format if None)

    Returns:
        Validation result with is_valid, issues, and stats

    Raises:
        404: Deck not found
        500: Library service error
    """
    client = LibraryServiceClient()

    try:
        return await client.validate_deck(
            deck_id=deck_id,
            format_name=format_name,
            tenant_id=user.tenant_id,
            user_id=user.user_id,
        )
    except NotFoundError as e:
        logger.warning(
            "Deck not found for validation",
            deck_id=str(deck_id),
            error=e.message,
        )
        return JSONResponse(
            status_code=status.HTTP_404_NOT_FOUND,
            content={"error": e.message, "code": "DECK_NOT_FOUND"},
        )
    except InternalServiceError as e:
        logger.error(
            "Library service error during deck validation",
            deck_id=str(deck_id),
            error=e.message,
        )
        return JSONResponse(
            status_code=status.HTTP_502_BAD_GATEWAY,
            content={"error": "Library service unavailable", "code": "SERVICE_ERROR"},
        )
    except ServiceClientError as e:
        logger.error(
            "Unexpected service error during deck validation",
            deck_id=str(deck_id),
            error=e.message,
            status_code=e.status_code,
        )
        return JSONResponse(
            status_code=status.HTTP_502_BAD_GATEWAY,
            content={"error": e.message, "code": "SERVICE_ERROR"},
        )
    finally:
        await client.close()


@router.get(
    "/decks/{deck_id}/analyze",
    response_model=dict,
    tags=["Decks"],
    summary="Analyze deck composition",
)
async def analyze_deck(
    deck_id: UUID,
    user: AuthCurrentUser,
) -> dict:
    """Analyze deck composition and statistics.

    Provides mana curve, color distribution, type breakdown.

    Args:
        deck_id: Deck UUID
        user: Authenticated user from JWT

    Returns:
        Complete deck analysis

    Raises:
        404: Deck not found
        500: Library service error
    """
    client = LibraryServiceClient()

    try:
        return await client.analyze_deck(
            deck_id=deck_id,
            tenant_id=user.tenant_id,
            user_id=user.user_id,
        )
    except NotFoundError as e:
        logger.warning(
            "Deck not found for analysis",
            deck_id=str(deck_id),
            error=e.message,
        )
        return JSONResponse(
            status_code=status.HTTP_404_NOT_FOUND,
            content={"error": e.message, "code": "DECK_NOT_FOUND"},
        )
    except InternalServiceError as e:
        logger.error(
            "Library service error during deck analysis",
            deck_id=str(deck_id),
            error=e.message,
        )
        return JSONResponse(
            status_code=status.HTTP_502_BAD_GATEWAY,
            content={"error": "Library service unavailable", "code": "SERVICE_ERROR"},
        )
    except ServiceClientError as e:
        logger.error(
            "Unexpected service error during deck analysis",
            deck_id=str(deck_id),
            error=e.message,
            status_code=e.status_code,
        )
        return JSONResponse(
            status_code=status.HTTP_502_BAD_GATEWAY,
            content={"error": e.message, "code": "SERVICE_ERROR"},
        )
    finally:
        await client.close()


@router.get(
    "/decks/{deck_id}/suggestions",
    response_model=dict,
    tags=["Decks"],
    summary="Get card suggestions for deck",
)
async def get_deck_suggestions(
    deck_id: UUID,
    user: AuthCurrentUser,
    limit: int = Query(10, ge=1, le=50, description="Maximum suggestions"),
) -> dict:
    """Get card suggestions for deck improvement.

    Suggests cards based on color identity, format staples, and gaps.

    Args:
        deck_id: Deck UUID
        user: Authenticated user from JWT
        limit: Maximum suggestions

    Returns:
        Deck suggestions with reasons

    Raises:
        404: Deck not found
        500: Library service error
    """
    client = LibraryServiceClient()

    try:
        return await client.get_deck_suggestions(
            deck_id=deck_id,
            limit=limit,
            tenant_id=user.tenant_id,
            user_id=user.user_id,
        )
    except NotFoundError as e:
        logger.warning(
            "Deck not found for suggestions",
            deck_id=str(deck_id),
            error=e.message,
        )
        return JSONResponse(
            status_code=status.HTTP_404_NOT_FOUND,
            content={"error": e.message, "code": "DECK_NOT_FOUND"},
        )
    except InternalServiceError as e:
        logger.error(
            "Library service error during deck suggestions",
            deck_id=str(deck_id),
            error=e.message,
        )
        return JSONResponse(
            status_code=status.HTTP_502_BAD_GATEWAY,
            content={"error": "Library service unavailable", "code": "SERVICE_ERROR"},
        )
    except ServiceClientError as e:
        logger.error(
            "Unexpected service error during deck suggestions",
            deck_id=str(deck_id),
            error=e.message,
            status_code=e.status_code,
        )
        return JSONResponse(
            status_code=status.HTTP_502_BAD_GATEWAY,
            content={"error": e.message, "code": "SERVICE_ERROR"},
        )
    finally:
        await client.close()


__all__ = ["router"]

"""Library proxy routes for BFF API Gateway.

Proxies requests to the Library Service while propagating
tenant/user context from JWT authentication.
"""

from typing import Annotated

from fastapi import APIRouter, Body, Depends, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from uuid import UUID

from structlog import get_logger

from bff_service.api.dependencies import CurrentUser, AuthCurrentUser
from bff_service.observability.logging_config import log_workflow_event
from bff_service.api.streaming import stream_ndjson, stream_sse
from bff_service.config import get_settings
from bff_service.services.library_client import LibraryServiceClient

logger = get_logger(__name__)

router = APIRouter()


# ================================================================================
# Request/Response Schemas
# ================================================================================


class LibraryItemResponse(BaseModel):
    """Response schema for library item."""

    id: str
    catalog_card_id: str
    card_name: str
    image_uri: str | None = None
    quantity: int
    condition: str | None = None
    language: str | None = None
    is_foil: bool = False
    location_id: str | None = None
    location_name: str | None = None
    deck_id: str | None = None
    deck_name: str | None = None
    deck_location_name: str | None = None
    created_at: str
    updated_at: str

    model_config = {"from_attributes": True}


class LibraryItemListResponse(BaseModel):
    """Response schema for paginated library items."""

    items: list[LibraryItemResponse]
    total: int
    page: int
    limit: int


class AddLibraryItemRequest(BaseModel):
    """Request schema for adding library item."""

    catalog_card_id: str = Field(..., description="Catalog card ID (e.g., Scryfall ID)")
    quantity: int = Field(..., ge=1, le=1000, description="Number of copies")
    condition: str = Field("near_mint", description="Card condition")
    language: str = Field("en", description="Card language")
    is_foil: bool = Field(False, description="Whether card is foil")
    is_sideboard: bool = Field(False, description="Whether card is in sideboard (only relevant when deck_id is set)")
    location_id: str | None = Field(None, description="Optional location to place card in")
    deck_id: str | None = Field(None, description="Optional deck to place card in (mutually exclusive with location_id)")


class UpdateLibraryItemRequest(BaseModel):
    """Request schema for updating library item."""

    quantity: int | None = Field(None, ge=1, le=1000)
    condition: str | None = None
    language: str | None = None
    is_foil: bool | None = None
    is_sideboard: bool | None = None
    location_id: str | None = Field(None, description="New location (None to unlocate)")
    deck_id: str | None = Field(None, description="New deck (None to remove from deck)")
    catalog_card_id: str | None = Field(None, description="Change edition (UUID of same card in catalog)")


class CreateLocationRequest(BaseModel):
    """Request schema for creating a location."""

    name: str = Field(..., min_length=1, max_length=255)
    location_type: str = Field(..., description="Type: binder, box, sleeve, etc.")
    description: str | None = Field(None, max_length=1000)


class UpdateLocationRequest(BaseModel):
    """Request schema for updating a location."""

    name: str | None = Field(None, min_length=1, max_length=255)
    location_type: str | None = None
    description: str | None = Field(None, max_length=1000)


class MoveItemRequest(BaseModel):
    """Request schema for moving an item to a location."""

    location_id: str | None = Field(None, description="New location UUID (null to unlocate)")


class LocationResponse(BaseModel):
    """Response schema for library location."""

    id: str
    name: str
    location_type: str
    description: str | None = None
    item_count: int = 0
    created_at: str
    updated_at: str

    model_config = {"from_attributes": True}


class LibraryStatsResponse(BaseModel):
    """Response schema for library statistics."""

    total_items: int
    total_cards: int
    foil_items: int


# ================================================================================
# Library Items Endpoints
# ================================================================================


@router.get(
    "/library/items",
    response_model=LibraryItemListResponse,
    tags=["Library"],
    summary="List library items",
)
async def list_library_items(
    user: AuthCurrentUser,
    page: int = Query(1, ge=1, description="Page number"),
    limit: int = Query(50, ge=1, le=100, description="Items per page"),
    search: str | None = Query(None, description="Search by card name"),
    condition: str | None = Query(None, description="Filter by condition"),
    is_foil: bool | None = Query(None, description="Filter by foil status"),
    set_code: str | None = Query(None, description="Filter by set code"),
    colors: str | None = Query(None, description="Filter by colors (comma-separated)"),
    min_price: float | None = Query(None, description="Minimum price in USD"),
    max_price: float | None = Query(None, description="Maximum price in USD"),
    location_id: str | None = Query(None, description="Filter by location"),
) -> dict:
    """List items in the user's library.

    Supports pagination and advanced filtering:
    - Search by card name
    - Filter by condition, foil status, set, colors, price
    - Filter by location

    Args:
        user: Authenticated user from JWT
        page: Page number (default: 1)
        limit: Items per page (default: 50, max: 100)
        search: Search by card name
        condition: Filter by condition
        is_foil: Filter by foil status
        set_code: Filter by set code
        colors: Filter by color identity (e.g., "U,B" for UB)
        min_price: Minimum price in USD
        max_price: Maximum price in USD
        location_id: Filter by location

    Returns:
        Paginated list of library items

    Raises:
        500: Library service error
    """
    client = LibraryServiceClient()

    try:
        return await client.list_items(
            page=page,
            limit=limit,
            search=search,
            condition=condition,
            is_foil=is_foil,
            set_code=set_code,
            colors=colors,
            min_price=min_price,
            max_price=max_price,
            location_id=location_id,
            tenant_id=user.tenant_id,
            user_id=user.user_id,
        )
    finally:
        await client.close()


# ================================================================================
# Library Streaming Endpoints
# NOTE: This route MUST be defined before /library/items/{item_id}
# so that FastAPI matches the static path "/stream" first.
# ================================================================================


@router.get(
    "/library/items/stream",
    tags=["Library"],
    summary="Stream library items",
)
async def stream_library_items(
    user: AuthCurrentUser,
    format: str = Query("ndjson", pattern="^(ndjson|sse)$", description="Stream format"),
    search: str | None = Query(None, description="Search by card name"),
    condition: str | None = Query(None, description="Filter by condition"),
    is_foil: bool | None = Query(None, description="Filter by foil status"),
    set_code: str | None = Query(None, description="Filter by set code"),
    colors: str | None = Query(None, description="Filter by colors (comma-separated)"),
    min_price: float | None = Query(None, description="Minimum price in USD"),
    max_price: float | None = Query(None, description="Maximum price in USD"),
    location_id: str | None = Query(None, description="Filter by location"),
    page_size: int = Query(100, ge=10, le=1000, description="Items per page when streaming"),
) -> StreamingResponse:
    """Stream library items as NDJSON or SSE.

    This endpoint streams items incrementally, reducing memory usage
    for large datasets. Each item is sent as it becomes available.

    **Formats:**
    - `ndjson`: Newline-Delimited JSON - simpler client implementation
    - `sse`: Server-Sent Events - standard with reconnection support

    **NDJSON Example:**
    ```json
    {"id": "abc", "card_name": "Lightning Bolt", "quantity": 4}
    {"id": "def", "card_name": "Black Lotus", "quantity": 1}
    ```

    **SSE Example:**
    ```
    event: message
    data: {"id": "abc", "card_name": "Lightning Bolt", "quantity": 4}

    event: message
    data: {"id": "def", "card_name": "Black Lotus", "quantity": 1}
    ```

    Args:
        user: Authenticated user from JWT
        format: Stream format (ndjson or sse)
        search: Search by card name
        condition: Filter by condition
        is_foil: Filter by foil status
        set_code: Filter by set code
        colors: Filter by color identity (e.g., "U,B" for UB)
        min_price: Minimum price in USD
        max_price: Maximum price in USD
        location_id: Filter by location
        page_size: Number of items per page (default: 100)

    Returns:
        StreamingResponse with NDJSON or SSE content type

    Raises:
        400: Invalid format parameter
        500: Library service error
    """
    settings = get_settings()

    # Check if streaming is enabled
    if not getattr(settings, "streaming_enabled", True):
        from fastapi import HTTPException

        raise HTTPException(
            status_code=503,
            detail="Streaming is disabled",
        )

    client = LibraryServiceClient()

    # Create an async generator for streaming items
    async def item_generator():
        try:
            async for item in client.stream_items(
                tenant_id=user.tenant_id,
                user_id=user.user_id,
                page_size=page_size,
                search=search,
                condition=condition,
                is_foil=is_foil,
                set_code=set_code,
                colors=colors,
                min_price=min_price,
                max_price=max_price,
                location_id=location_id,
            ):
                yield item
        except Exception as e:
            logger.error("Error during item streaming", error=str(e))
        finally:
            await client.close()

    # Return appropriate streaming format
    if format == "sse":
        return stream_sse(item_generator(), event_type="item")
    else:
        return stream_ndjson(item_generator())


# ================================================================================
# Library Catalog IDs Endpoint
# NOTE: Must be defined before /library/items/{item_id} to avoid path capture.
# ================================================================================


@router.get(
    "/library/items/catalog-ids",
    tags=["Library"],
    summary="Get distinct catalog item IDs in user's collection",
)
async def get_collection_catalog_ids(
    user: AuthCurrentUser,
) -> dict:
    """Get distinct catalog_item_ids from the user's library.

    Lightweight endpoint used by semantic search to know which
    catalog items the user owns before querying the vector index.
    """
    client = LibraryServiceClient()
    try:
        catalog_ids = await client.get_collection_catalog_ids(
            tenant_id=user.tenant_id,
            user_id=user.user_id,
        )
        return {"catalog_item_ids": catalog_ids}
    finally:
        await client.close()


# ================================================================================
# Library Item Detail Endpoints
# ================================================================================


@router.get(
    "/library/items/{item_id}",
    response_model=LibraryItemResponse,
    tags=["Library"],
    summary="Get library item",
)
async def get_library_item(
    item_id: str,
    user: AuthCurrentUser,
) -> dict:
    """Get a specific library item by ID.

    Args:
        item_id: Library item UUID
        user: Authenticated user from JWT

    Returns:
        Library item data

    Raises:
        404: Item not found
        500: Library service error
    """
    client = LibraryServiceClient()

    try:
        return await client.get_item(
            item_id=item_id,
            tenant_id=user.tenant_id,
            user_id=user.user_id,
        )
    finally:
        await client.close()


@router.post(
    "/library/items",
    response_model=LibraryItemResponse,
    status_code=201,
    tags=["Library"],
    summary="Add library item",
)
async def add_library_item(
    item_data: AddLibraryItemRequest,
    user: AuthCurrentUser,
) -> dict:
    """Add a new card to the user's library.

    Args:
        item_data: Item data to add
        user: Authenticated user from JWT

    Returns:
        Created item data

    Raises:
        400: Invalid item data
        404: Catalog card not found
        500: Library service error
    """
    client = LibraryServiceClient()

    try:
        result = await client.add_item(
            catalog_card_id=item_data.catalog_card_id,
            quantity=item_data.quantity,
            condition=item_data.condition,
            language=item_data.language,
            is_foil=item_data.is_foil,
            is_sideboard=item_data.is_sideboard,
            location_id=item_data.location_id,
            deck_id=item_data.deck_id,
            tenant_id=user.tenant_id,
            user_id=user.user_id,
        )

        # Log workflow event
        log_workflow_event(
            event="item_added",
            workflow="library_management",
            entity_type="library_item",
            entity_id=result.get("id"),
            item_name=result.get("card_name"),
            quantity=item_data.quantity,
        )

        return result
    finally:
        await client.close()


@router.put(
    "/library/items/{item_id}",
    response_model=LibraryItemResponse,
    tags=["Library"],
    summary="Update library item",
)
async def update_library_item(
    item_id: str,
    item_data: UpdateLibraryItemRequest,
    user: AuthCurrentUser,
) -> dict:
    """Update a library item.

    Only include fields that should be updated.

    Args:
        item_id: Library item UUID
        item_data: Item data to update
        user: Authenticated user from JWT

    Returns:
        Updated item data

    Raises:
        404: Item not found
        400: Invalid update data
        500: Library service error
    """
    client = LibraryServiceClient()

    try:
        result = await client.update_item(
            item_id=item_id,
            quantity=item_data.quantity,
            condition=item_data.condition,
            language=item_data.language,
            is_foil=item_data.is_foil,
            is_sideboard=item_data.is_sideboard,
            location_id=item_data.location_id,
            deck_id=item_data.deck_id,
            catalog_card_id=item_data.catalog_card_id,
            tenant_id=user.tenant_id,
            user_id=user.user_id,
        )

        # Log workflow event
        log_workflow_event(
            event="item_updated",
            workflow="library_management",
            entity_type="library_item",
            entity_id=item_id,
            item_name=result.get("card_name") if result else None,
        )

        return result
    finally:
        await client.close()


@router.delete(
    "/library/items/{item_id}",
    status_code=204,
    tags=["Library"],
    summary="Delete library item",
)
async def delete_library_item(
    item_id: str,
    user: AuthCurrentUser,
) -> None:
    """Delete a library item.

    Args:
        item_id: Library item UUID
        user: Authenticated user from JWT

    Raises:
        404: Item not found
        500: Library service error
    """
    client = LibraryServiceClient()

    try:
        await client.delete_item(
            item_id=item_id,
            tenant_id=user.tenant_id,
            user_id=user.user_id,
        )

        # Log workflow event
        log_workflow_event(
            event="item_deleted",
            workflow="library_management",
            entity_type="library_item",
            entity_id=item_id,
        )
    finally:
        await client.close()


@router.put(
    "/library/items/{item_id}/location",
    response_model=LibraryItemResponse,
    tags=["Library"],
    summary="Move item to location",
)
async def move_item_to_location(
    item_id: str,
    request_data: MoveItemRequest,
    user: AuthCurrentUser,
) -> dict:
    """Move an item to a different location.

    Set location_id to null to unlocate the item.

    Args:
        item_id: Library item UUID
        request_data: Request data with location_id
        user: Authenticated user from JWT

    Returns:
        Updated item data

    Raises:
        404: Item or location not found
        400: Invalid location
        500: Library service error
    """
    client = LibraryServiceClient()

    try:
        return await client.move_item(
            item_id=item_id,
            location_id=request_data.location_id,
            tenant_id=user.tenant_id,
            user_id=user.user_id,
        )
    finally:
        await client.close()


# ================================================================================
# Library Locations Endpoints
# ================================================================================


@router.get(
    "/library/locations",
    response_model=list[LocationResponse],
    tags=["Library"],
    summary="List library locations",
)
async def list_library_locations(
    user: AuthCurrentUser,
) -> list[dict]:
    """List all locations in the user's library.

    Args:
        user: Authenticated user from JWT

    Returns:
        List of locations with item counts

    Raises:
        500: Library service error
    """
    client = LibraryServiceClient()

    try:
        return await client.list_locations(
            tenant_id=user.tenant_id,
            user_id=user.user_id,
        )
    finally:
        await client.close()


@router.post(
    "/library/locations",
    response_model=LocationResponse,
    status_code=201,
    tags=["Library"],
    summary="Create library location",
)
async def create_library_location(
    location_data: CreateLocationRequest,
    user: AuthCurrentUser,
) -> dict:
    """Create a new location in the library.

    Args:
        location_data: Location data
        user: Authenticated user from JWT

    Returns:
        Created location data

    Raises:
        400: Invalid location data
        500: Library service error
    """
    client = LibraryServiceClient()

    try:
        result = await client.create_location(
            name=location_data.name,
            location_type=location_data.location_type,
            description=location_data.description,
            tenant_id=user.tenant_id,
            user_id=user.user_id,
        )

        # Log workflow event
        log_workflow_event(
            event="location_created",
            workflow="library_management",
            entity_type="location",
            entity_id=result.get("id"),
            location_name=location_data.name,
            location_type=location_data.location_type,
        )

        return result
    finally:
        await client.close()


@router.get(
    "/library/locations/{location_id}",
    response_model=LocationResponse,
    tags=["Library"],
    summary="Get library location",
)
async def get_library_location(
    location_id: str,
    user: AuthCurrentUser,
) -> dict:
    """Get a specific location by ID.

    Args:
        location_id: Location UUID
        user: Authenticated user from JWT

    Returns:
        Location data

    Raises:
        404: Location not found
        500: Library service error
    """
    client = LibraryServiceClient()

    try:
        return await client.get_location(
            location_id=location_id,
            tenant_id=user.tenant_id,
            user_id=user.user_id,
        )
    finally:
        await client.close()


@router.put(
    "/library/locations/{location_id}",
    response_model=LocationResponse,
    tags=["Library"],
    summary="Update library location",
)
async def update_library_location(
    location_id: str,
    location_data: UpdateLocationRequest,
    user: AuthCurrentUser,
) -> dict:
    """Update a location.

    Only include fields that should be updated.

    Args:
        location_id: Location UUID
        location_data: Location data to update
        user: Authenticated user from JWT

    Returns:
        Updated location data

    Raises:
        404: Location not found
        400: Invalid update data
        500: Library service error
    """
    client = LibraryServiceClient()

    try:
        return await client.update_location(
            location_id=location_id,
            name=location_data.name,
            location_type=location_data.location_type,
            description=location_data.description,
            tenant_id=user.tenant_id,
            user_id=user.user_id,
        )
    finally:
        await client.close()


@router.delete(
    "/library/locations/{location_id}",
    status_code=204,
    tags=["Library"],
    summary="Delete library location",
)
async def delete_library_location(
    location_id: str,
    user: AuthCurrentUser,
) -> None:
    """Delete a location.

    Fails if the location contains items.

    Args:
        location_id: Location UUID
        user: Authenticated user from JWT

    Raises:
        404: Location not found
        400: Location contains items
        500: Library service error
    """
    client = LibraryServiceClient()

    try:
        await client.delete_location(
            location_id=location_id,
            tenant_id=user.tenant_id,
            user_id=user.user_id,
        )
    finally:
        await client.close()


@router.get(
    "/library/locations/{location_id}/items",
    response_model=LibraryItemListResponse,
    tags=["Library"],
    summary="List items in location",
)
async def get_location_items(
    location_id: str,
    user: AuthCurrentUser,
    page: int = Query(1, ge=1),
    limit: int = Query(50, ge=1, le=100),
) -> dict:
    """Get items in a specific location.

    Args:
        location_id: Location UUID
        user: Authenticated user from JWT
        page: Page number
        limit: Items per page

    Returns:
        Paginated list of items in location

    Raises:
        404: Location not found
        500: Library service error
    """
    client = LibraryServiceClient()

    try:
        return await client.get_location_items(
            location_id=location_id,
            page=page,
            limit=limit,
            tenant_id=user.tenant_id,
            user_id=user.user_id,
        )
    finally:
        await client.close()


@router.get(
    "/library/locations/{location_id}/stats",
    tags=["Library"],
    summary="Get location statistics",
)
async def get_location_stats(
    location_id: str,
    user: AuthCurrentUser,
) -> dict:
    """Get statistics for a specific location.

    Args:
        location_id: Location UUID
        user: Authenticated user from JWT

    Returns:
        Location statistics

    Raises:
        404: Location not found
        500: Library service error
    """
    client = LibraryServiceClient()

    try:
        return await client.get_location_stats(
            location_id=location_id,
            tenant_id=user.tenant_id,
            user_id=user.user_id,
        )
    finally:
        await client.close()


# ================================================================================
# Library Statistics
# ================================================================================


@router.get(
    "/library/stats",
    response_model=LibraryStatsResponse,
    tags=["Library"],
    summary="Get library statistics",
)
async def get_library_stats(
    user: AuthCurrentUser,
) -> dict:
    """Get overall library statistics.

    Args:
        user: Authenticated user from JWT

    Returns:
        Library statistics

    Raises:
        500: Library service error
    """
    client = LibraryServiceClient()

    try:
        return await client.get_stats(
            tenant_id=user.tenant_id,
            user_id=user.user_id,
        )
    finally:
        await client.close()


@router.get(
    "/library/health",
    tags=["Library"],
    summary="Library service health check",
)
async def library_health() -> dict:
    """Check Library Service health.

    Returns:
        Health status

    Raises:
        503: Library service unavailable
    """
    client = LibraryServiceClient()

    try:
        return await client.health_check()
    finally:
        await client.close()


__all__ = ["router"]

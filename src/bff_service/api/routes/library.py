"""Library proxy routes for BFF API Gateway.

Proxies requests to the Library Service while propagating
tenant/user context from JWT authentication.
"""

import asyncio
import csv
import io
import os
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Body, Depends, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from structlog import get_logger

from bff_service.api.dependencies import CurrentUser, AuthCurrentUser
from bff_service.observability.logging_config import log_workflow_event
from bff_service.api.streaming import stream_ndjson, stream_sse
from bff_service.api.websocket.manager import get_connection_manager
from bff_service.config import get_settings
from bff_service.services import import_service
from bff_service.services.library_client import LibraryServiceClient
from bff_service.services.search_client import SearchServiceClient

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
    set_name: str | None = None
    artist: str | None = None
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
    is_sideboard: bool = False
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


class CollectionTimelinePoint(BaseModel):
    """Un punto mensual en la evolución de la colección."""

    month: str
    cards_added: int


class LibraryStatsResponse(BaseModel):
    """Response schema for library statistics."""

    total_items: int
    total_cards: int
    foil_items: int
    color_breakdown: dict[str, int] = {}
    type_breakdown: dict[str, int] = {}
    set_breakdown: dict[str, int] = {}
    collection_timeline: list[CollectionTimelinePoint] = []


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
    "/library/audit",
    tags=["Library"],
    summary="Get library audit log",
)
async def get_library_audit(
    user: AuthCurrentUser,
    limit: int = Query(20, ge=1, le=100, description="Max entries to return"),
    action: str | None = Query(None, description="Filter by action: added, updated, removed"),
) -> dict:
    """Get audit log for the user's library.

    Returns the most recent changes to the collection.

    Args:
        user: Authenticated user from JWT
        limit: Max entries to return
        action: Optional action filter

    Returns:
        Paginated audit log entries

    Raises:
        500: Library service error
    """
    client = LibraryServiceClient()

    try:
        return await client.get_audit_log(
            limit=limit,
            action=action,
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


# ================================================================================
# Import Preview — Chunk 2
# ================================================================================

# Alias maps for auto-detecting column roles
_COLUMN_ALIASES: dict[str, list[str]] = {
    "name": ["name", "card name", "card_name", "nombre", "carta"],
    "quantity": ["quantity", "qty", "count", "cantidad", "copies"],
    "condition": ["condition", "cond", "condicion", "condición", "estado"],
    "language": ["language", "lang", "idioma", "langue"],
    "foil": ["foil", "is_foil", "es_foil"],
    "set": ["set", "set_code", "edition", "expansion", "set code"],
}

MAX_IMPORT_ROWS = 1000
MAX_IMPORT_FILE_SIZE = 10 * 1024 * 1024  # 10 MB
ALLOWED_IMPORT_EXTENSIONS = {".csv", ".xlsx"}
ALLOWED_IMPORT_CONTENT_TYPES = {
    "text/csv",
    "text/plain",
    "application/octet-stream",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}


def _detect_column_mapping(columns: list[str]) -> dict[str, str | None]:
    """Auto-detect which CSV column maps to which import field."""
    mapping: dict[str, str | None] = {field: None for field in _COLUMN_ALIASES}
    normalized = {col.strip().lower(): col for col in columns}

    for field, aliases in _COLUMN_ALIASES.items():
        for alias in aliases:
            if alias in normalized:
                mapping[field] = normalized[alias]
                break

    return mapping


def _parse_csv(content: bytes) -> tuple[list[str], list[dict[str, Any]]]:
    """Parse CSV bytes into (columns, rows)."""
    text = content.decode("utf-8-sig", errors="replace")
    reader = csv.DictReader(io.StringIO(text))
    columns = list(reader.fieldnames or [])
    rows = [dict(row) for row in reader]
    return columns, rows


def _parse_xlsx(content: bytes) -> tuple[list[str], list[dict[str, Any]]]:
    """Parse XLSX bytes into (columns, rows)."""
    try:
        import openpyxl  # noqa: PLC0415
    except ImportError as exc:
        raise HTTPException(status_code=422, detail="openpyxl no está instalado") from exc

    wb = openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    ws = wb.active
    if ws is None:
        return [], []

    rows_iter = ws.iter_rows(values_only=True)
    header_row = next(rows_iter, None)
    if header_row is None:
        return [], []

    columns = [str(cell) if cell is not None else "" for cell in header_row]
    rows: list[dict[str, Any]] = []
    for row in rows_iter:
        rows.append({columns[i]: (cell if cell is not None else "") for i, cell in enumerate(row)})

    return columns, rows


class ImportPreviewResponse(BaseModel):
    """Response schema for import file preview."""

    columns: list[str]
    detected_mapping: dict[str, str | None]
    sample_rows: list[dict[str, Any]]  # Primeras 5 filas para mostrar en UI
    all_rows: list[dict[str, Any]]     # Todas las filas para enviar al importar
    total_rows: int


@router.post(
    "/library/import/preview",
    response_model=ImportPreviewResponse,
    tags=["Library"],
    summary="Preview import file columns and sample data",
)
async def import_preview(
    user: AuthCurrentUser,
    file: UploadFile = File(...),
) -> ImportPreviewResponse:
    """Parse a CSV or XLSX file and return column metadata + sample rows.

    Detects column roles automatically and returns the first 5 rows as preview.
    Maximum supported file size: 1000 data rows.
    """
    # Validar extensión
    ext = os.path.splitext(file.filename or "")[1].lower()
    if ext not in ALLOWED_IMPORT_EXTENSIONS:
        raise HTTPException(
            status_code=422,
            detail=f"Extensión no permitida: {ext!r}. Usar .csv o .xlsx",
        )

    # Validar content-type
    content_type = (file.content_type or "").split(";")[0].strip()
    if content_type and content_type not in ALLOWED_IMPORT_CONTENT_TYPES:
        raise HTTPException(
            status_code=422,
            detail=f"Content-type no permitido: {content_type!r}",
        )

    # Leer con límite de tamaño
    content = await file.read(MAX_IMPORT_FILE_SIZE + 1)
    if len(content) > MAX_IMPORT_FILE_SIZE:
        raise HTTPException(
            status_code=413,
            detail=f"Archivo demasiado grande. Máximo permitido: {MAX_IMPORT_FILE_SIZE // (1024 * 1024)} MB",
        )

    filename = (file.filename or "").lower()

    if filename.endswith(".xlsx"):
        columns, rows = _parse_xlsx(content)
    else:
        # Default to CSV for .csv or unknown extensions
        columns, rows = _parse_csv(content)

    if len(rows) > MAX_IMPORT_ROWS:
        raise HTTPException(
            status_code=422,
            detail=f"El archivo tiene {len(rows)} filas, máximo permitido: {MAX_IMPORT_ROWS}",
        )

    detected_mapping = _detect_column_mapping(columns)

    return ImportPreviewResponse(
        columns=columns,
        detected_mapping=detected_mapping,
        sample_rows=rows[:5],
        all_rows=rows,
        total_rows=len(rows),
    )


# ================================================================================
# Import Start / Status — Chunk 3
# ================================================================================


class ImportStartRequest(BaseModel):
    """Request para iniciar una importación en background."""

    rows: list[dict[str, Any]] = Field(..., min_length=1)
    column_mapping: dict[str, str | None]
    location_id: str | None = None
    deck_id: str | None = None

    @property
    def name_column(self) -> str | None:
        return self.column_mapping.get("name")

    def model_post_init(self, __context: Any) -> None:
        if not self.column_mapping.get("name"):
            raise ValueError("column_mapping debe incluir la clave 'name' para identificar la columna del nombre")


class ImportStartResponse(BaseModel):
    """Respuesta al iniciar una importación."""

    job_id: str
    status: str
    total: int


class ImportJobStatusResponse(BaseModel):
    """Estado de un trabajo de importación."""

    job_id: str
    status: str
    total: int
    processed: int
    created: int
    skipped: int
    errors: list[dict[str, Any]]


# Referencias fuertes a las tasks de import en curso: el event loop solo mantiene
# __REDACTADO_PASSWORD__ references a las tasks y, sin esto, una task puede ser recolectada por el GC
# a mitad de la importación (anti-patrón documentado en asyncio.create_task).
_import_background_tasks: set[asyncio.Task[None]] = set()


@router.post(
    "/library/import/start",
    response_model=ImportStartResponse,
    status_code=202,
    tags=["Library"],
    summary="Iniciar importación de colección en background",
)
async def import_start(
    request_data: ImportStartRequest,
    user: AuthCurrentUser,
) -> ImportStartResponse:
    """Inicia el procesamiento background de las filas de un archivo importado.

    Retorna inmediatamente con un job_id. El progreso se emite via WebSocket
    con mensajes tipo "import_progress".
    """
    user_id_str = str(user.user_id)
    tenant_id_str = str(user.tenant_id)

    job = import_service.create_job(
        user_id=user_id_str,
        tenant_id=tenant_id_str,
        total=len(request_data.rows),
    )
    job_id = job.job_id

    connection_manager = get_connection_manager()

    async def _run_import() -> None:
        library_client = LibraryServiceClient()
        search_client = SearchServiceClient()
        try:
            await import_service.start_import(
                job_id=job_id,
                user_id=user_id_str,
                tenant_id=tenant_id_str,
                library_id=user_id_str,  # library es por usuario, el cliente usa auth headers
                rows=request_data.rows,
                column_mapping=request_data.column_mapping,
                location_id=request_data.location_id,
                deck_id=request_data.deck_id,
                connection_manager=connection_manager,
                search_client=search_client,
                library_client=library_client,
            )
        finally:
            await library_client.close()
            await search_client.close()

    task = asyncio.create_task(_run_import())
    _import_background_tasks.add(task)
    task.add_done_callback(_import_background_tasks.discard)

    return ImportStartResponse(job_id=job_id, status="pending", total=len(request_data.rows))


@router.get(
    "/library/import/{job_id}/status",
    response_model=ImportJobStatusResponse,
    tags=["Library"],
    summary="Consultar estado de una importación",
)
async def import_status(
    job_id: str,
    user: AuthCurrentUser,
) -> ImportJobStatusResponse:
    """Retorna el estado actual de un job de importación.

    Solo el usuario propietario puede consultar su propio job.
    """
    job = import_service.get_job(job_id, str(user.user_id))
    if job is None:
        raise HTTPException(status_code=404, detail="Job no encontrado")

    return ImportJobStatusResponse(
        job_id=job.job_id,
        status=job.status,
        total=job.total,
        processed=job.processed,
        created=job.created,
        skipped=job.skipped,
        errors=job.errors,
    )


__all__ = ["router"]

"""Library Service client.

Provides HTTP client for communicating with the Library Service.
Handles user library operations: items, locations, stats.
"""

from collections.abc import AsyncGenerator
from typing import Any
from uuid import UUID

from structlog import get_logger

from bff_service.config import get_settings
from bff_service.services.base_client import (
    BaseServiceClient,
)

logger = get_logger(__name__)

# Sentinel value to distinguish "not provided" from "explicitly None"
_UNSET = object()


class LibraryServiceClient(BaseServiceClient):
    """HTTP client for Library Service.

    Provides methods for:
    - Managing library items (CRUD)
    - Managing library locations
    - Getting library statistics
    - Moving items between locations
    """

    def __init__(self) -> None:
        """Initialize Library Service client."""
        settings = get_settings()
        super().__init__(
            base_url=settings.library_service_url,
            service_name="library",
        )

    # ========================================================================
    # Library Items
    # ========================================================================

    async def list_items(
        self,
        page: int = 1,
        limit: int = 50,
        search: str | None = None,
        condition: str | None = None,
        is_foil: bool | None = None,
        set_code: str | None = None,
        colors: str | None = None,
        min_price: float | None = None,
        max_price: float | None = None,
        location_id: UUID | str | None = None,
        is_for_sale: bool | None = None,
        tenant_id: UUID | str | None = None,
        user_id: UUID | str | None = None,
    ) -> dict[str, Any]:
        """List items in the user's library.

        Args:
            page: Page number (default: 1)
            limit: Items per page (default: 50, max: 100)
            search: Search by card name (optional)
            condition: Filter by condition (mint, near_mint, etc.)
            is_foil: Filter by foil status
            set_code: Filter by set code (e.g., "dmu", "neo")
            colors: Filter by color identity (comma-separated: "U,B" for UB)
            min_price: Minimum price in USD
            max_price: Maximum price in USD
            location_id: Filter by location ID
            tenant_id: Tenant ID for multi-tenancy
            user_id: User ID for context

        Returns:
            Paginated list of items with metadata

        Raises:
            BadRequestError: Invalid request parameters
            ServiceClientError: Other service errors
        """
        params: dict[str, Any] = {
            "page": page,
            "limit": min(limit, 100),
        }

        if search:
            params["search"] = search
        if condition:
            params["condition"] = condition
        if is_foil is not None:
            params["is_foil"] = str(is_foil).lower()
        if set_code:
            params["set_code"] = set_code
        if colors:
            params["colors"] = colors
        if min_price is not None:
            params["min_price"] = str(min_price)
        if max_price is not None:
            params["max_price"] = str(max_price)
        if location_id:
            params["location_id"] = str(location_id)
        if is_for_sale is not None:
            params["is_for_sale"] = str(is_for_sale).lower()

        logger.info(
            "Listing library items",
            page=page,
            limit=limit,
            search=search,
            set_code=set_code,
        )

        return await self.get(  # type: ignore[no-any-return]
            "/library",
            tenant_id=tenant_id,
            user_id=user_id,
            params=params,
        )

    async def get_item(
        self,
        item_id: UUID | str,
        tenant_id: UUID | str | None = None,
        user_id: UUID | str | None = None,
    ) -> dict[str, Any]:
        """Get a specific library item by ID.

        Args:
            item_id: Library item UUID
            tenant_id: Tenant ID for multi-tenancy
            user_id: User ID for context

        Returns:
            Library item data

        Raises:
            NotFoundError: Item not found
            ServiceClientError: Other service errors
        """
        return await self.get(  # type: ignore[no-any-return]
            f"/library/items/{item_id}",
            tenant_id=tenant_id,
            user_id=user_id,
        )

    async def add_item(
        self,
        catalog_card_id: str,
        quantity: int,
        condition: str = "near_mint",
        language: str = "en",
        is_foil: bool = False,
        is_sideboard: bool = False,
        location_id: UUID | str | None = None,
        deck_id: UUID | str | None = None,
        tenant_id: UUID | str | None = None,
        user_id: UUID | str | None = None,
    ) -> dict[str, Any]:
        """Add a new card to the user's library.

        Args:
            catalog_card_id: Catalog card ID (e.g., Scryfall ID)
            quantity: Number of copies
            condition: Card condition (default: near_mint)
            language: Card language (default: en)
            is_foil: Whether card is foil
            is_sideboard: Whether card is in sideboard (only relevant when deck_id is set)
            location_id: Optional location to place card in
            deck_id: Optional deck to place card in (mutually exclusive with location_id)
            tenant_id: Tenant ID for multi-tenancy
            user_id: User ID for context

        Returns:
            Created item data

        Raises:
            BadRequestError: Invalid request data
            ServiceClientError: Other service errors
        """
        json_data = {
            "catalog_card_id": catalog_card_id,
            "quantity": quantity,
            "condition": condition,
            "language": language,
            "is_foil": is_foil,
            "is_sideboard": is_sideboard,
        }

        if location_id:
            json_data["location_id"] = str(location_id)

        if deck_id:
            json_data["deck_id"] = str(deck_id)

        logger.info(
            "Adding item to library",
            catalog_card_id=catalog_card_id,
            quantity=quantity,
        )

        return await self.post(  # type: ignore[no-any-return]
            "/library/items",
            tenant_id=tenant_id,
            user_id=user_id,
            json_data=json_data,
        )

    async def update_item(
        self,
        item_id: UUID | str,
        quantity: int | None = None,
        condition: str | None = None,
        language: str | None = None,
        is_foil: bool | None = None,
        is_sideboard: bool | None = None,
        location_id: UUID | str | None | object = _UNSET,
        deck_id: UUID | str | None | object = _UNSET,
        catalog_card_id: str | None = None,
        tenant_id: UUID | str | None = None,
        user_id: UUID | str | None = None,
    ) -> dict[str, Any]:
        """Update a library item.

        Args:
            item_id: Library item UUID
            quantity: New quantity
            condition: New condition
            language: New language
            is_foil: New foil status
            is_sideboard: New sideboard status
            location_id: New location (None to unlocate, omit to not change)
            deck_id: New deck (None to remove from deck, omit to not change)
            tenant_id: Tenant ID for multi-tenancy
            user_id: User ID for context

        Returns:
            Updated item data

        Raises:
            NotFoundError: Item not found
            BadRequestError: Invalid request data
            ServiceClientError: Other service errors
        """
        json_data: dict[str, Any] = {}

        if quantity is not None:
            json_data["quantity"] = quantity
        if condition is not None:
            json_data["condition"] = condition
        if language is not None:
            json_data["language"] = language
        if is_foil is not None:
            json_data["is_foil"] = is_foil
        if is_sideboard is not None:
            json_data["is_sideboard"] = is_sideboard
        if catalog_card_id is not None:
            json_data["catalog_item_id"] = catalog_card_id
        # location_id and deck_id can be explicitly set to null to clear them
        # Use sentinel to distinguish "not provided" from "explicitly None"
        if location_id is not _UNSET:
            json_data["location_id"] = str(location_id) if location_id is not None else None
        if deck_id is not _UNSET:
            json_data["deck_id"] = str(deck_id) if deck_id is not None else None

        logger.info(
            "Updating library item",
            item_id=item_id,
            updates=list(json_data.keys()),
        )

        return await self.put(  # type: ignore[no-any-return]
            f"/library/items/{item_id}",
            tenant_id=tenant_id,
            user_id=user_id,
            json_data=json_data,
        )

    async def delete_item(
        self,
        item_id: UUID | str,
        tenant_id: UUID | str | None = None,
        user_id: UUID | str | None = None,
    ) -> None:
        """Delete a library item.

        Args:
            item_id: Library item UUID
            tenant_id: Tenant ID for multi-tenancy
            user_id: User ID for context

        Raises:
            NotFoundError: Item not found
            ServiceClientError: Other service errors
        """
        logger.info("Deleting library item", item_id=item_id)

        await self.delete(
            f"/library/items/{item_id}",
            tenant_id=tenant_id,
            user_id=user_id,
        )

    async def move_item(
        self,
        item_id: UUID | str,
        location_id: UUID | str | None,
        tenant_id: UUID | str | None = None,
        user_id: UUID | str | None = None,
    ) -> dict[str, Any]:
        """Move an item to a different location.

        Args:
            item_id: Library item UUID
            location_id: New location ID (None to unlocate)
            tenant_id: Tenant ID for multi-tenancy
            user_id: User ID for context

        Returns:
            Updated item data

        Raises:
            NotFoundError: Item or location not found
            BadRequestError: Invalid request
            ServiceClientError: Other service errors
        """
        json_data = {"location_id": str(location_id)} if location_id else {}

        logger.info(
            "Moving item to location",
            item_id=item_id,
            location_id=location_id,
        )

        return await self.put(  # type: ignore[no-any-return]
            f"/library/items/{item_id}/location",
            tenant_id=tenant_id,
            user_id=user_id,
            json_data=json_data,
        )

    # ========================================================================
    # Library Locations
    # ========================================================================

    async def list_locations(
        self,
        tenant_id: UUID | str | None = None,
        user_id: UUID | str | None = None,
    ) -> list[dict[str, Any]]:
        """List all locations in the user's library.

        Args:
            tenant_id: Tenant ID for multi-tenancy
            user_id: User ID for context

        Returns:
            List of locations with item counts

        Raises:
            ServiceClientError: Service errors
        """
        result = await self.get(
            "/library/locations",
            tenant_id=tenant_id,
            user_id=user_id,
        )

        # Library Service returns {"locations": [...], "total": N}
        if isinstance(result, dict):
            return result.get("locations", [])  # type: ignore[no-any-return]
        return result if isinstance(result, list) else []

    async def create_location(
        self,
        name: str,
        location_type: str,
        description: str | None = None,
        tenant_id: UUID | str | None = None,
        user_id: UUID | str | None = None,
    ) -> dict[str, Any]:
        """Create a new location.

        Args:
            name: Location name
            location_type: Type (binder, box, sleeve, etc.)
            description: Optional description
            tenant_id: Tenant ID for multi-tenancy
            user_id: User ID for context

        Returns:
            Created location data

        Raises:
            BadRequestError: Invalid request data
            ServiceClientError: Other service errors
        """
        json_data: dict[str, Any] = {
            "name": name,
            "location_type": location_type,
        }

        if description:
            json_data["description"] = description

        logger.info(
            "Creating library location",
            name=name,
            location_type=location_type,
        )

        return await self.post(  # type: ignore[no-any-return]
            "/library/locations",
            tenant_id=tenant_id,
            user_id=user_id,
            json_data=json_data,
        )

    async def get_location(
        self,
        location_id: UUID | str,
        tenant_id: UUID | str | None = None,
        user_id: UUID | str | None = None,
    ) -> dict[str, Any]:
        """Get a specific location by ID.

        Args:
            location_id: Location UUID
            tenant_id: Tenant ID for multi-tenancy
            user_id: User ID for context

        Returns:
            Location data

        Raises:
            NotFoundError: Location not found
            ServiceClientError: Other service errors
        """
        return await self.get(  # type: ignore[no-any-return]
            f"/library/locations/{location_id}",
            tenant_id=tenant_id,
            user_id=user_id,
        )

    async def update_location(
        self,
        location_id: UUID | str,
        name: str | None = None,
        location_type: str | None = None,
        description: str | None = None,
        tenant_id: UUID | str | None = None,
        user_id: UUID | str | None = None,
    ) -> dict[str, Any]:
        """Update a location.

        Args:
            location_id: Location UUID
            name: New name
            location_type: New type
            description: New description
            tenant_id: Tenant ID for multi-tenancy
            user_id: User ID for context

        Returns:
            Updated location data

        Raises:
            NotFoundError: Location not found
            BadRequestError: Invalid request data
            ServiceClientError: Other service errors
        """
        json_data: dict[str, Any] = {}

        if name is not None:
            json_data["name"] = name
        if location_type is not None:
            json_data["location_type"] = location_type
        if description is not None:
            json_data["description"] = description

        logger.info(
            "Updating library location",
            location_id=location_id,
            updates=list(json_data.keys()),
        )

        return await self.put(  # type: ignore[no-any-return]
            f"/library/locations/{location_id}",
            tenant_id=tenant_id,
            user_id=user_id,
            json_data=json_data,
        )

    async def delete_location(
        self,
        location_id: UUID | str,
        tenant_id: UUID | str | None = None,
        user_id: UUID | str | None = None,
    ) -> None:
        """Delete a location.

        Args:
            location_id: Location UUID
            tenant_id: Tenant ID for multi-tenancy
            user_id: User ID for context

        Raises:
            NotFoundError: Location not found
            BadRequestError: Location contains items
            ServiceClientError: Other service errors
        """
        logger.info("Deleting library location", location_id=location_id)

        await self.delete(
            f"/library/locations/{location_id}",
            tenant_id=tenant_id,
            user_id=user_id,
        )

    async def get_location_items(
        self,
        location_id: UUID | str,
        page: int = 1,
        limit: int = 50,
        tenant_id: UUID | str | None = None,
        user_id: UUID | str | None = None,
    ) -> dict[str, Any]:
        """Get items in a specific location.

        Args:
            location_id: Location UUID
            page: Page number
            limit: Items per page
            tenant_id: Tenant ID for multi-tenancy
            user_id: User ID for context

        Returns:
            Paginated list of items in location

        Raises:
            NotFoundError: Location not found
            ServiceClientError: Other service errors
        """
        return await self.get(  # type: ignore[no-any-return]
            f"/library/locations/{location_id}/items",
            tenant_id=tenant_id,
            user_id=user_id,
            params={"page": page, "limit": min(limit, 100)},
        )

    async def get_location_stats(
        self,
        location_id: UUID | str,
        tenant_id: UUID | str | None = None,
        user_id: UUID | str | None = None,
    ) -> dict[str, Any]:
        """Get statistics for a specific location.

        Args:
            location_id: Location UUID
            tenant_id: Tenant ID for multi-tenancy
            user_id: User ID for context

        Returns:
            Location statistics

        Raises:
            NotFoundError: Location not found
            ServiceClientError: Other service errors
        """
        return await self.get(  # type: ignore[no-any-return]
            f"/library/locations/{location_id}/stats",
            tenant_id=tenant_id,
            user_id=user_id,
        )

    # ========================================================================
    # Library Statistics
    # ========================================================================

    async def get_stats(
        self,
        tenant_id: UUID | str | None = None,
        user_id: UUID | str | None = None,
    ) -> dict[str, Any]:
        """Get overall library statistics.

        Args:
            tenant_id: Tenant ID for multi-tenancy
            user_id: User ID for context

        Returns:
            Library statistics (total_items, total_cards, foil_items, etc.)

        Raises:
            ServiceClientError: Service errors
        """
        return await self.get(  # type: ignore[no-any-return]
            "/library/stats",
            tenant_id=tenant_id,
            user_id=user_id,
        )

    async def get_audit_log(
        self,
        limit: int = 20,
        action: str | None = None,
        tenant_id: UUID | str | None = None,
        user_id: UUID | str | None = None,
    ) -> dict[str, Any]:
        """Get audit log for the user's library.

        Args:
            limit: Max entries to return (default 20, max 100)
            action: Optional filter by action (added, updated, removed)
            tenant_id: Tenant ID for multi-tenancy
            user_id: User ID for context

        Returns:
            Paginated audit log entries

        Raises:
            ServiceClientError: Service errors
        """
        params: dict[str, Any] = {"limit": min(limit, 100)}
        if action:
            params["action"] = action

        return await self.get(  # type: ignore[no-any-return]
            "/library/audit",
            tenant_id=tenant_id,
            user_id=user_id,
            params=params,
        )

    async def health_check(self) -> dict[str, Any]:
        """Check Library Service health.

        Returns:
            Health status

        Raises:
            ServiceUnavailableError: Service is down
        """
        return await self.get("/library/health")  # type: ignore[no-any-return]

    # ========================================================================
    # Streaming Support
    # ========================================================================

    async def stream_items(
        self,
        tenant_id: UUID | str | None = None,
        user_id: UUID | str | None = None,
        page_size: int = 100,
        **filters: Any,
    ) -> AsyncGenerator[dict[str, Any], None]:
        """Stream library items across all pages.

        This method automatically handles pagination, yielding items
        as they are fetched from each page. This is useful for exporting
        large datasets without loading everything into memory.

        Args:
            tenant_id: Tenant ID for multi-tenancy
            user_id: User ID for context
            page_size: Number of items per page (default: 100, max: 100)
            **filters: Additional filters (search, condition, is_foil, etc.)

        Yields:
            Individual library items as dictionaries

        Raises:
            BadRequestError: Invalid request parameters
            ServiceClientError: Other service errors

        Example:
            ```python
            async for item in library_client.stream_items(
                tenant_id=tenant_id,
                user_id=user_id,
                search="Lightning",
                page_size=50,
            ):
                print(item["card_name"], item["quantity"])
            ```
        """
        page = 1
        items_yielded = 0

        while True:
            # Fetch next page
            page_data = await self.list_items(
                page=page,
                limit=min(page_size, 100),
                tenant_id=tenant_id,
                user_id=user_id,
                **filters,
            )

            # Extract items from response
            items = page_data.get("items", [])
            if not items:
                break

            # Yield each item
            for item in items:
                yield item
                items_yielded += 1

            # Check if we've fetched all items
            total = page_data.get("total")
            if total is not None and items_yielded >= total:
                break

            # If we got fewer items than page_size, we're done
            if len(items) < page_size:
                break

            page += 1

    # ========================================================================
    # Deck Management
    # ========================================================================

    async def create_deck(
        self,
        name: str,
        game_id: UUID | str,
        format_id: UUID | str | None = None,
        description: str | None = None,
        location_id: UUID | str | None = None,
        commander_id: UUID | str | None = None,
        tenant_id: UUID | str | None = None,
        user_id: UUID | str | None = None,
    ) -> dict[str, Any]:
        """Create a new deck.

        Args:
            name: Deck name
            game_id: Game UUID (MTG, Pokémon, etc.)
            format_id: Format UUID (Standard, Modern, etc.)
            description: Optional description
            location_id: Location where deck is stored
            commander_id: Commander card ID (for Commander format)
            tenant_id: Tenant ID for multi-tenancy
            user_id: User ID for context

        Returns:
            Created deck data

        Raises:
            BadRequestError: Invalid request data
            ServiceClientError: Other service errors
        """
        json_data: dict[str, Any] = {
            "name": name,
            "game_id": str(game_id),
        }

        if format_id:
            json_data["format_id"] = str(format_id)
        if description:
            json_data["description"] = description
        if location_id:
            json_data["location_id"] = str(location_id)
        if commander_id:
            json_data["commander_id"] = str(commander_id)

        logger.info(
            "Creating deck",
            name=name,
            game_id=game_id,
        )

        return await self.post(  # type: ignore[no-any-return]
            "/decks",
            tenant_id=tenant_id,
            user_id=user_id,
            json_data=json_data,
        )

    async def list_decks(
        self,
        game_id: UUID | str | None = None,
        format_id: UUID | str | None = None,
        location_id: UUID | str | None = None,
        include_archived: bool = False,
        is_visible: bool | None = None,
        tenant_id: UUID | str | None = None,
        user_id: UUID | str | None = None,
    ) -> dict[str, Any]:
        """List all decks for the user.

        Args:
            game_id: Filter by game
            format_id: Filter by format
            location_id: Filter by location/container
            include_archived: Include archived decks
            tenant_id: Tenant ID for multi-tenancy
            user_id: User ID for context

        Returns:
            List of decks with total count

        Raises:
            ServiceClientError: Service errors
        """
        params: dict[str, Any] = {}

        if game_id:
            params["game_id"] = str(game_id)
        if format_id:
            params["format_id"] = str(format_id)
        if location_id:
            params["location_id"] = str(location_id)
        if include_archived:
            params["include_archived"] = "true"
        if is_visible is not None:
            params["is_visible"] = str(is_visible).lower()

        logger.info(
            "Listing decks",
            game_id=game_id,
            format_id=format_id,
            location_id=location_id,
        )

        return await self.get(  # type: ignore[no-any-return]
            "/decks",
            tenant_id=tenant_id,
            user_id=user_id,
            params=params,
        )

    async def get_deck(
        self,
        deck_id: UUID | str,
        tenant_id: UUID | str | None = None,
        user_id: UUID | str | None = None,
    ) -> dict[str, Any]:
        """Get a specific deck by ID.

        Args:
            deck_id: Deck UUID
            tenant_id: Tenant ID for multi-tenancy
            user_id: User ID for context

        Returns:
            Deck data

        Raises:
            NotFoundError: Deck not found
            ServiceClientError: Other service errors
        """
        return await self.get(  # type: ignore[no-any-return]
            f"/decks/{deck_id}",
            tenant_id=tenant_id,
            user_id=user_id,
        )

    async def update_deck(
        self,
        deck_id: UUID | str,
        name: str | None | type(Ellipsis) = ...,  # type: ignore[valid-type]
        description: str | None | type(Ellipsis) = ...,  # type: ignore[valid-type]
        location_id: UUID | str | None | type(Ellipsis) = ...,  # type: ignore[valid-type]
        format_id: UUID | str | None | type(Ellipsis) = ...,  # type: ignore[valid-type]
        is_archived: bool | None | type(Ellipsis) = ...,  # type: ignore[valid-type]
        commander_id: UUID | str | None | type(Ellipsis) = ...,  # type: ignore[valid-type]
        tenant_id: UUID | str | None = None,
        user_id: UUID | str | None = None,
    ) -> dict[str, Any]:
        """Update a deck.

        Args:
            deck_id: Deck UUID
            name: New name (None to unset, Ellipsis to not change)
            description: New description (None to unset, Ellipsis to not change)
            location_id: New location (None to unset, Ellipsis to not change)
            format_id: New format (None to unset, Ellipsis to not change)
            is_archived: Archive/unarchive (Ellipsis to not change)
            commander_id: Commander card ID (None to unset, Ellipsis to not change)
            tenant_id: Tenant ID for multi-tenancy
            user_id: User ID for context

        Returns:
            Updated deck data

        Raises:
            NotFoundError: Deck not found
            BadRequestError: Invalid request data
            ServiceClientError: Other service errors
        """
        json_data: dict[str, Any] = {}

        if name is not ... and name is not None:
            json_data["name"] = name
        if description is not ...:
            json_data["description"] = description
        if location_id is not ...:
            json_data["location_id"] = str(location_id) if location_id is not None else None
        if format_id is not ...:
            json_data["format_id"] = str(format_id) if format_id is not None else None
        if is_archived is not ... and is_archived is not None:
            json_data["is_archived"] = is_archived
        if commander_id is not ...:
            json_data["commander_id"] = str(commander_id) if commander_id is not None else None

        logger.info(
            "Updating deck",
            deck_id=deck_id,
            updates=list(json_data.keys()),
        )

        return await self.patch(  # type: ignore[no-any-return]
            f"/decks/{deck_id}",
            tenant_id=tenant_id,
            user_id=user_id,
            json_data=json_data,
        )

    async def delete_deck(
        self,
        deck_id: UUID | str,
        tenant_id: UUID | str | None = None,
        user_id: UUID | str | None = None,
    ) -> None:
        """Delete a deck.

        Note: Cards in the deck will be unassigned (deck_id set to NULL).

        Args:
            deck_id: Deck UUID
            tenant_id: Tenant ID for multi-tenancy
            user_id: User ID for context

        Raises:
            NotFoundError: Deck not found
            ServiceClientError: Other service errors
        """
        logger.info("Deleting deck", deck_id=deck_id)

        await self.delete(
            f"/decks/{deck_id}",
            tenant_id=tenant_id,
            user_id=user_id,
        )

    async def get_deck_items(
        self,
        deck_id: UUID | str,
        page: int = 1,
        limit: int = 50,
        tenant_id: UUID | str | None = None,
        user_id: UUID | str | None = None,
    ) -> dict[str, Any]:
        """Get items in a deck.

        Args:
            deck_id: Deck UUID
            page: Page number
            limit: Items per page
            tenant_id: Tenant ID for multi-tenancy
            user_id: User ID for context

        Returns:
            Paginated list of items in deck

        Raises:
            NotFoundError: Deck not found
            ServiceClientError: Other service errors
        """
        return await self.get(  # type: ignore[no-any-return]
            f"/decks/{deck_id}/items",
            tenant_id=tenant_id,
            user_id=user_id,
            params={"page": page, "limit": min(limit, 100)},
        )

    async def get_deck_stats(
        self,
        deck_id: UUID | str,
        tenant_id: UUID | str | None = None,
        user_id: UUID | str | None = None,
    ) -> dict[str, Any]:
        """Get statistics for a deck.

        Args:
            deck_id: Deck UUID
            tenant_id: Tenant ID for multi-tenancy
            user_id: User ID for context

        Returns:
            Deck statistics

        Raises:
            NotFoundError: Deck not found
            ServiceClientError: Other service errors
        """
        return await self.get(  # type: ignore[no-any-return]
            f"/decks/{deck_id}/stats",
            tenant_id=tenant_id,
            user_id=user_id,
        )


    async def get_collection_catalog_ids(
        self,
        tenant_id: UUID | str | None = None,
        user_id: UUID | str | None = None,
    ) -> list[str]:
        """Get distinct catalog_item_ids from the user's library.

        Returns:
            List of UUID strings for catalog items the user owns.
        """
        result = await self.get(
            "/library/items/catalog-ids",
            tenant_id=tenant_id,
            user_id=user_id,
        )
        return result.get("catalog_item_ids", [])  # type: ignore[no-any-return]

    async def batch_add_items(
        self,
        library_id: str,
        items: list[dict[str, Any]],
        tenant_id: UUID | str | None = None,
        user_id: UUID | str | None = None,
    ) -> dict[str, Any]:
        """Add multiple items to the library in one request.

        Args:
            library_id: Library ID (unused by the service — context comes from auth headers)
            items: List of item dicts (catalog_card_id, quantity, condition, language, etc.)
            tenant_id: Tenant ID for multi-tenancy
            user_id: User ID for context

        Returns:
            BatchAddItemResult: {"created": N, "skipped": N, "errors": [...]}
        """
        logger.info("Batch adding items", count=len(items))

        return await self.post(  # type: ignore[no-any-return]
            "/library/items/batch",
            tenant_id=tenant_id,
            user_id=user_id,
            json_data={"items": items},
        )

    async def get_items_by_canonical_names(
        self,
        canonical_names: list[str],
        tenant_id: UUID | str | None = None,
        user_id: UUID | str | None = None,
    ) -> dict[str, Any]:
        """Get user's library items filtered by a list of canonical names.

        Used by semantic search to find which cards from vector search
        results the user actually owns.

        Args:
            canonical_names: List of canonical card names to filter by
            tenant_id: Tenant ID for multi-tenancy
            user_id: User ID for context

        Returns:
            Dict with 'items' list containing library items with card details
        """
        return await self.post(  # type: ignore[no-any-return]
            "/library/items/by-canonical-names",
            tenant_id=tenant_id,
            user_id=user_id,
            json_data={"canonical_names": canonical_names},
        )

    # ========================================================================
    # Deckbuilder Methods
    # ========================================================================

    async def validate_deck(
        self,
        deck_id: UUID | str,
        format_name: str | None = None,
        tenant_id: UUID | str | None = None,
        user_id: UUID | str | None = None,
    ) -> dict[str, Any]:
        """Validate a deck against format rules.

        Args:
            deck_id: Deck UUID
            format_name: Format to validate against (uses deck format if None)
            tenant_id: Tenant ID for multi-tenancy
            user_id: User ID for context

        Returns:
            Validation result with is_valid, issues, and stats

        Raises:
            NotFoundError: Deck not found
            ServiceClientError: Other service errors
        """
        logger.info(
            "Validating deck",
            deck_id=deck_id,
            format_name=format_name,
        )

        # Build URL with query param
        url = f"/decks/{deck_id}/validate"
        if format_name:
            url = f"{url}?format_name={format_name}"

        return await self.post(  # type: ignore[no-any-return]
            url,
            tenant_id=tenant_id,
            user_id=user_id,
            json_data={},
        )

    async def analyze_deck(
        self,
        deck_id: UUID | str,
        tenant_id: UUID | str | None = None,
        user_id: UUID | str | None = None,
    ) -> dict[str, Any]:
        """Analyze deck composition and statistics.

        Args:
            deck_id: Deck UUID
            tenant_id: Tenant ID for multi-tenancy
            user_id: User ID for context

        Returns:
            Complete deck analysis (mana curve, colors, types)

        Raises:
            NotFoundError: Deck not found
            ServiceClientError: Other service errors
        """
        logger.info("Analyzing deck", deck_id=deck_id)

        return await self.get(  # type: ignore[no-any-return]
            f"/decks/{deck_id}/analyze",
            tenant_id=tenant_id,
            user_id=user_id,
        )

    async def get_deck_suggestions(
        self,
        deck_id: UUID | str,
        limit: int = 10,
        tenant_id: UUID | str | None = None,
        user_id: UUID | str | None = None,
    ) -> dict[str, Any]:
        """Get card suggestions for deck improvement.

        Args:
            deck_id: Deck UUID
            limit: Maximum suggestions
            tenant_id: Tenant ID for multi-tenancy
            user_id: User ID for context

        Returns:
            Deck suggestions with reasons

        Raises:
            NotFoundError: Deck not found
            ServiceClientError: Other service errors
        """
        logger.info(
            "Getting deck suggestions",
            deck_id=deck_id,
            limit=limit,
        )

        return await self.get(  # type: ignore[no-any-return]
            f"/decks/{deck_id}/suggestions",
            tenant_id=tenant_id,
            user_id=user_id,
            params={"limit": min(limit, 50)},
        )

    # ========================================================================
    # DeckCard — lista abstracta del mazo
    # ========================================================================

    async def add_deck_card(
        self,
        deck_id: UUID | str,
        catalog_item_id: UUID | str,
        quantity: int = 1,
        is_sideboard: bool = False,
        preferred_print_id: UUID | str | None = None,
        tenant_id: UUID | str | None = None,
        user_id: UUID | str | None = None,
    ) -> dict[str, Any]:
        """Agregar una carta a la lista del mazo."""
        json_data: dict[str, Any] = {
            "catalog_item_id": str(catalog_item_id),
            "quantity": quantity,
            "is_sideboard": is_sideboard,
        }
        if preferred_print_id is not None:
            json_data["preferred_print_id"] = str(preferred_print_id)

        return await self.post(  # type: ignore[no-any-return]
            f"/decks/{deck_id}/cards",
            tenant_id=tenant_id,
            user_id=user_id,
            json_data=json_data,
        )

    async def get_deck_cards(
        self,
        deck_id: UUID | str,
        is_sideboard: bool | None = None,
        only_proxies: bool = False,
        page: int = 1,
        limit: int = 100,
        tenant_id: UUID | str | None = None,
        user_id: UUID | str | None = None,
    ) -> dict[str, Any]:
        """Listar cartas del mazo con owned_count y proxy_count."""
        params: dict[str, Any] = {"page": page, "limit": min(limit, 200), "only_proxies": only_proxies}
        if is_sideboard is not None:
            params["is_sideboard"] = is_sideboard

        return await self.get(  # type: ignore[no-any-return]
            f"/decks/{deck_id}/cards",
            tenant_id=tenant_id,
            user_id=user_id,
            params=params,
        )

    async def update_deck_card(
        self,
        deck_id: UUID | str,
        card_id: UUID | str,
        quantity: int | None = None,
        preferred_print_id: UUID | str | None = None,
        clear_preferred_print: bool = False,
        tenant_id: UUID | str | None = None,
        user_id: UUID | str | None = None,
    ) -> dict[str, Any]:
        """Actualizar cantidad o arte de proxy de una carta en el mazo."""
        json_data: dict[str, Any] = {"clear_preferred_print": clear_preferred_print}
        if quantity is not None:
            json_data["quantity"] = quantity
        if preferred_print_id is not None:
            json_data["preferred_print_id"] = str(preferred_print_id)

        return await self.patch(  # type: ignore[no-any-return]
            f"/decks/{deck_id}/cards/{card_id}",
            tenant_id=tenant_id,
            user_id=user_id,
            json_data=json_data,
        )

    async def delete_deck_card(
        self,
        deck_id: UUID | str,
        card_id: UUID | str,
        tenant_id: UUID | str | None = None,
        user_id: UUID | str | None = None,
    ) -> None:
        """Eliminar una carta de la lista del mazo."""
        await self.delete(
            f"/decks/{deck_id}/cards/{card_id}",
            tenant_id=tenant_id,
            user_id=user_id,
        )


__all__ = ["LibraryServiceClient"]

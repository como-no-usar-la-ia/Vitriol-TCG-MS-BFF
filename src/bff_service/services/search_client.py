"""Search Service client.

Provides HTTP client for communicating with the Search Service.
Handles catalog search with filters, autocomplete, and metadata queries.
"""

from typing import Any
from uuid import UUID

from structlog import get_logger

from bff_service.config import get_settings
from bff_service.services.base_client import (
    BaseServiceClient,
)
from bff_service.services.base_client import (
    NotFoundError as ServiceNotFoundError,
)

logger = get_logger(__name__)


class SearchServiceClient(BaseServiceClient):
    """HTTP client for Search Service.

    Provides methods for:
    - Searching catalog cards with filters
    - Getting autocomplete suggestions
    - Getting card details by ID
    - Getting metadata (sets, rarities, types)
    """

    def __init__(self) -> None:
        """Initialize Search Service client."""
        settings = get_settings()
        super().__init__(
            base_url=settings.search_service_url,
            service_name="search",
        )

    async def search(
        self,
        query: str,
        *,
        page: int = 1,
        limit: int = 50,
        game_id: UUID | str | None = None,
        set_code: str | None = None,
        rarity: str | None = None,
        colors: list[str] | None = None,
        color_mode: str = "include",
        min_cmc: float | None = None,
        max_cmc: float | None = None,
        min_price: float | None = None,
        max_price: float | None = None,
        card_type: str | None = None,
        is_foil: bool = False,
        legal_in: list[str] | None = None,
        tenant_id: UUID | str | None = None,
        user_id: UUID | str | None = None,
    ) -> dict[str, Any]:
        """Search catalog cards with filters.

        Args:
            query: Search query for card name
            page: Page number (1-indexed)
            limit: Results per page (1-100)
            game_id: Filter by game ID
            set_code: Filter by set code
            rarity: Filter by rarity
            colors: Color filter (W,U,B,R,G,C)
            color_mode: Color matching mode (exact, include, any)
            min_cmc: Minimum converted mana cost
            max_cmc: Maximum converted mana cost
            min_price: Minimum price in USD
            max_price: Maximum price in USD
            card_type: Filter by card type
            is_foil: Only foil cards
            tenant_id: Tenant ID for multi-tenancy
            user_id: User ID for context

        Returns:
            Search response with items, total, page, limit, has_next

        Raises:
            BadRequestError: Invalid request parameters
            ServiceClientError: Other service errors
        """
        json_data: dict[str, Any] = {
            "query": query,
            "page": page,
            "limit": min(limit, 100),
        }

        if game_id:
            json_data["game_id"] = str(game_id)
        if set_code:
            json_data["set_code"] = set_code
        if rarity:
            json_data["rarity"] = rarity
        if colors:
            json_data["colors"] = colors
        if color_mode:
            json_data["color_mode"] = color_mode
        if min_cmc is not None:
            json_data["min_cmc"] = min_cmc
        if max_cmc is not None:
            json_data["max_cmc"] = max_cmc
        if min_price is not None:
            json_data["min_price"] = min_price
        if max_price is not None:
            json_data["max_price"] = max_price
        if card_type:
            json_data["card_type"] = card_type
        if is_foil:
            json_data["is_foil"] = is_foil
        if legal_in:
            json_data["legal_in"] = legal_in

        logger.info(
            "Searching catalog",
            query=query,
            page=page,
            limit=limit,
        )

        return await self.post(
            "/search",
            tenant_id=tenant_id,
            user_id=user_id,
            json_data=json_data,
        )

    async def suggest(
        self,
        query: str,
        *,
        limit: int = 10,
        game_id: UUID | str | None = None,
        tenant_id: UUID | str | None = None,
        user_id: UUID | str | None = None,
    ) -> dict[str, Any]:
        """Get autocomplete suggestions for card names.

        Args:
            query: Search query
            limit: Number of suggestions (1-50)
            game_id: Filter by game ID
            tenant_id: Tenant ID for multi-tenancy
            user_id: User ID for context

        Returns:
            Suggestions with items (id, name, set_name, image_uri)

        Raises:
            BadRequestError: Invalid request parameters
            ServiceClientError: Other service errors
        """
        json_data: dict[str, Any] = {
            "query": query,
            "limit": min(limit, 50),
        }

        if game_id:
            json_data["game_id"] = str(game_id)

        logger.info(
            "Getting autocomplete suggestions",
            query=query,
            limit=limit,
        )

        return await self.post(
            "/search/suggest",
            tenant_id=tenant_id,
            user_id=user_id,
            json_data=json_data,
        )

    async def get_item(
        self,
        item_id: UUID | str,
        *,
        tenant_id: UUID | str | None = None,
        user_id: UUID | str | None = None,
    ) -> dict[str, Any] | None:
        """Get a specific catalog item by ID.

        Args:
            item_id: Item UUID
            tenant_id: Tenant ID for multi-tenancy
            user_id: User ID for context

        Returns:
            Catalog item data or None if not found
        """
        try:
            return await self.get(
                f"/search/item/{item_id}",
                tenant_id=tenant_id,
                user_id=user_id,
            )
        except ServiceNotFoundError:
            return None

    async def get_sets(
        self,
        *,
        game_id: UUID | str | None = None,
        tenant_id: UUID | str | None = None,
        user_id: UUID | str | None = None,
    ) -> dict[str, Any]:
        """Get all available card sets with card counts.

        Args:
            game_id: Filter by game ID
            tenant_id: Tenant ID for multi-tenancy
            user_id: User ID for context

        Returns:
            Sets response with items (set_id, set_name, card_count)

        Raises:
            ServiceClientError: Service errors
        """
        params: dict[str, Any] = {}
        if game_id:
            params["game_id"] = str(game_id)

        logger.info("Getting card sets")

        return await self.get(
            "/search/sets",
            tenant_id=tenant_id,
            user_id=user_id,
            params=params,
        )

    async def get_rarities(
        self,
        *,
        game_id: UUID | str | None = None,
        tenant_id: UUID | str | None = None,
        user_id: UUID | str | None = None,
    ) -> dict[str, Any]:
        """Get all available rarity values.

        Args:
            game_id: Filter by game ID
            tenant_id: Tenant ID for multi-tenancy
            user_id: User ID for context

        Returns:
            Rarities response with items list

        Raises:
            ServiceClientError: Service errors
        """
        params: dict[str, Any] = {}
        if game_id:
            params["game_id"] = str(game_id)

        logger.info("Getting rarities")

        return await self.get(
            "/search/rarities",
            tenant_id=tenant_id,
            user_id=user_id,
            params=params,
        )

    async def get_types(
        self,
        *,
        game_id: UUID | str | None = None,
        tenant_id: UUID | str | None = None,
        user_id: UUID | str | None = None,
    ) -> dict[str, Any]:
        """Get all available card types (Creature, Instant, etc.).

        Args:
            game_id: Filter by game ID
            tenant_id: Tenant ID for multi-tenancy
            user_id: User ID for context

        Returns:
            Types response with items list

        Raises:
            ServiceClientError: Service errors
        """
        params: dict[str, Any] = {}
        if game_id:
            params["game_id"] = str(game_id)

        logger.info("Getting card types")

        return await self.get(
            "/search/types",
            tenant_id=tenant_id,
            user_id=user_id,
            params=params,
        )

    async def health_check(self) -> dict[str, Any]:
        """Check Search Service health.

        Returns:
            Health status with status, service, version, timestamp

        Raises:
            ServiceUnavailableError: Service is down
        """
        return await self.get("/search/health")

    async def search_unique_names(
        self,
        query: str,
        *,
        limit: int = 20,
        game_id: UUID | str | None = None,
        tenant_id: UUID | str | None = None,
        user_id: UUID | str | None = None,
    ) -> dict[str, Any]:
        """Search for unique card names (grouped by canonical_name).

        Returns card names with print_count for autocomplete
        where you want unique names, then let user select which print.

        Args:
            query: Search query for card name
            limit: Maximum results (1-50)
            game_id: Filter by game ID
            tenant_id: Tenant ID for multi-tenancy
            user_id: User ID for context

        Returns:
            Response with items containing:
            - name: Unique card name
            - print_count: Number of different prints
            - representative_id: ID of one card (for preview)
            - image_uri: Preview image

        Raises:
            BadRequestError: Invalid request parameters
            ServiceClientError: Other service errors
        """
        params: dict[str, Any] = {
            "q": query,
            "limit": min(limit, 50),
        }

        if game_id:
            params["game_id"] = str(game_id)

        logger.info(
            "Searching unique card names",
            query=query,
            limit=limit,
        )

        return await self.get(
            "/search/names",
            tenant_id=tenant_id,
            user_id=user_id,
            params=params,
        )

    async def get_card_versions(
        self,
        name: str,
        *,
        game_id: UUID | str | None = None,
        tenant_id: UUID | str | None = None,
        user_id: UUID | str | None = None,
    ) -> dict[str, Any]:
        """Get all versions/prints of a specific card.

        Args:
            name: Exact card name to search
            game_id: Filter by game ID
            tenant_id: Tenant ID for multi-tenancy
            user_id: User ID for context

        Returns:
            Response with:
            - name: Card name that was searched
            - total: Total number of versions
            - versions: List of all prints with set info, prices, etc.

        Raises:
            ServiceClientError: Service errors
        """
        params: dict[str, Any] = {
            "name": name,
        }

        if game_id:
            params["game_id"] = str(game_id)

        logger.info(
            "Getting card versions",
            name=name,
        )

        return await self.get(
            "/search/versions",
            tenant_id=tenant_id,
            user_id=user_id,
            params=params,
        )

    async def find_by_translated_name(
        self,
        name: str,
        lang: str,
        *,
        game_id: UUID | str | None = None,
        limit: int = 10,
        tenant_id: UUID | str | None = None,
        user_id: UUID | str | None = None,
    ) -> list[dict[str, Any]]:
        """Find cards by their printed name in a non-English language.

        Uses the printed_name_{lang} columns to resolve a non-English OCR
        name (e.g., "Dragón de Shivan") to the English canonical name.

        Args:
            name: Printed card name in the target language
            lang: Language code: es, fr, it, pt, de
            game_id: Filter by game ID
            limit: Maximum results
            tenant_id: Tenant ID for multi-tenancy
            user_id: User ID for context

        Returns:
            List of matching catalog item dicts (canonical name in "name" key)

        Raises:
            ServiceClientError: Service errors
        """
        params: dict[str, Any] = {
            "name": name,
            "lang": lang,
            "limit": min(limit, 20),
        }

        if game_id:
            params["game_id"] = str(game_id)

        logger.info(
            "Finding card by translated name",
            name=name,
            lang=lang,
        )

        result = await self.get(
            "/search/by-translated-name",
            tenant_id=tenant_id,
            user_id=user_id,
            params=params,
        )
        return result.get("items", [])

    async def find_by_any_translated_name(
        self,
        name: str,
        *,
        game_id: UUID | str | None = None,
        limit: int = 10,
        tenant_id: UUID | str | None = None,
        user_id: UUID | str | None = None,
    ) -> list[dict[str, Any]]:
        """Find cards by printed name across ALL supported non-English languages.

        Fallback for when language detection fails (e.g., "Tolsimir Sangrelobo"
        has no accents so it's incorrectly detected as English).
        """
        params: dict[str, Any] = {"name": name, "limit": min(limit, 20)}
        if game_id:
            params["game_id"] = str(game_id)

        result = await self.get(
            "/search/by-any-translated-name",
            tenant_id=tenant_id,
            user_id=user_id,
            params=params,
        )
        return result.get("items", [])

    async def find_by_set_and_number(
        self,
        set_code: str,
        collector_number: str,
        *,
        game_id: UUID | str | None = None,
        tenant_id: UUID | str | None = None,
        user_id: UUID | str | None = None,
    ) -> dict[str, Any] | None:
        """Find a specific card by set code and collector number.

        This is the most precise way to identify a card, as the combination
        of set_code + collector_number is unique.

        Use this for OCR-based matching where you have the set info from
        the bottom of the card.

        Args:
            set_code: Set code (e.g., "ONE", "BRO", "LAI-001")
            collector_number: Collector number (e.g., "123", "001")
            game_id: Filter by game ID
            tenant_id: Tenant ID for multi-tenancy
            user_id: User ID for context

        Returns:
            Catalog item data or None if not found

        Raises:
            ServiceClientError: Service errors
        """
        params: dict[str, Any] = {
            "set_code": set_code,
            "collector_number": collector_number,
        }

        if game_id:
            params["game_id"] = str(game_id)

        logger.info(
            "Finding card by set and number",
            set_code=set_code,
            collector_number=collector_number,
        )

        try:
            return await self.get(
                "/search/by-set",
                tenant_id=tenant_id,
                user_id=user_id,
                params=params,
            )
        except ServiceNotFoundError:
            return None


__all__ = ["SearchServiceClient"]

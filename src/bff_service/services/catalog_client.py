"""Catalog Service client.

Provides HTTP client for communicating with the Catalog Service.
Handles card search, catalog import, and card resolution operations.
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


class CatalogServiceClient(BaseServiceClient):
    """HTTP client for Catalog Service.

    Provides methods for:
    - Searching cards in the catalog
    - Resolving cards from raw text
    - Importing catalog data
    - Getting card details by ID
    """

    def __init__(self) -> None:
        """Initialize Catalog Service client."""
        settings = get_settings()
        super().__init__(
            base_url=settings.catalog_service_url,
            service_name="catalog",
        )

    async def search_cards(
        self,
        name: str | None = None,
        set_code: str | None = None,
        game_code: str | None = None,
        limit: int = 10,
        tenant_id: UUID | str | None = None,
        user_id: UUID | str | None = None,
    ) -> list[dict[str, Any]]:
        """Search for cards in the catalog.

        Args:
            name: Card name or partial name (fuzzy search)
            set_code: Filter by set code (e.g., "dmu", "neo")
            game_code: Filter by game (e.g., "mtg", "lairen"). None = all games.
            limit: Maximum results (1-100, default: 10)
            tenant_id: Tenant ID for multi-tenancy
            user_id: User ID for context

        Returns:
            List of matching cards

        Raises:
            BadRequestError: Invalid request parameters
            ServiceClientError: Other service errors
        """
        params: dict[str, Any] = {"limit": min(limit, 100)}
        if game_code:
            params["game_code"] = game_code

        if name:
            params["name"] = name
        if set_code:
            params["set_code"] = set_code

        logger.info(
            "Searching catalog cards",
            name=name,
            set_code=set_code,
            limit=limit,
        )

        result = await self.get(
            "/catalog/items",
            tenant_id=tenant_id,
            user_id=user_id,
            params=params,
        )

        return result if isinstance(result, list) else []

    async def resolve_card(
        self,
        raw_text: str,
        set_code: str | None = None,
        tenant_id: UUID | str | None = None,
        user_id: UUID | str | None = None,
    ) -> dict[str, Any]:
        """Resolve a card from raw text.

        Useful for OCR results or user input normalization.

        Args:
            raw_text: Raw card text (e.g., "Lightning Bolt")
            set_code: Optional set code filter
            tenant_id: Tenant ID for multi-tenancy
            user_id: User ID for context

        Returns:
            Resolution result with candidates

        Raises:
            BadRequestError: Invalid request
            ServiceClientError: Other service errors
        """
        json_data: dict[str, Any] = {"raw_text": raw_text}

        if set_code:
            json_data["set_code"] = set_code

        logger.info(
            "Resolving card from text",
            raw_text=raw_text,
            set_code=set_code,
        )

        return await self.post(
            "/catalog/resolve",
            tenant_id=tenant_id,
            user_id=user_id,
            json_data=json_data,
        )

    async def get_card_by_id(
        self,
        card_id: str,
        tenant_id: UUID | str | None = None,
        user_id: UUID | str | None = None,
    ) -> dict[str, Any] | None:
        """Get a specific card by its ID.

        Args:
            card_id: Card UUID
            tenant_id: Tenant ID for multi-tenancy
            user_id: User ID for context

        Returns:
            Card data or None if not found
        """
        try:
            return await self.get(
                f"/catalog/items/{card_id}",
                tenant_id=tenant_id,
                user_id=user_id,
            )
        except ServiceNotFoundError:
            return None

    async def import_catalog(
        self,
        game_code: str = "mtg",
        full_import: bool = True,
        tenant_id: UUID | str | None = None,
        user_id: UUID | str | None = None,
    ) -> dict[str, Any]:
        """Import catalog data from external source (Scryfall).

        **Warning:** This operation can take 5-10 minutes for full import.

        Args:
            game_code: Game code (only "mtg" supported)
            full_import: Full import or incremental
            tenant_id: Tenant ID for multi-tenancy
            user_id: User ID for context

        Returns:
            Import statistics

        Raises:
            BadRequestError: Invalid game code or parameters
            ServiceTimeoutError: Import timeout
            ServiceClientError: Other service errors
        """
        json_data = {
            "game_code": game_code,
            "full_import": full_import,
        }

        logger.info(
            "Starting catalog import",
            game_code=game_code,
            full_import=full_import,
        )

        return await self.post(
            "/catalog/import",
            tenant_id=tenant_id,
            user_id=user_id,
            json_data=json_data,
        )

    async def health_check(self) -> dict[str, Any]:
        """Check Catalog Service health.

        Returns:
            Health status

        Raises:
            ServiceUnavailableError: Service is down
        """
        return await self.get("/catalog/health")


__all__ = ["CatalogServiceClient"]

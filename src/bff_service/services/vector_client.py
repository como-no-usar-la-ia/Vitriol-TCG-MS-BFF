"""Vector Indexer Service client.

Provides HTTP client for communicating with the Vector Indexer Service.
Handles semantic search using embeddings.
"""

from typing import Any, cast
from uuid import UUID

from structlog import get_logger

from bff_service.config import get_settings
from bff_service.services.base_client import BaseServiceClient

logger = get_logger(__name__)


class VectorServiceClient(BaseServiceClient):
    """HTTP client for Vector Indexer Service.

    Provides methods for:
    - Semantic search on card catalog
    """

    def __init__(self) -> None:
        """Initialize Vector Service client."""
        settings = get_settings()
        super().__init__(
            base_url=settings.vector_service_url,
            service_name="vector",
        )

    async def semantic_search(
        self,
        query: str,
        limit: int = 20,
        game_id: UUID | None = None,
        min_similarity: float = 0.5,
        colors: list[str] | None = None,
        color_mode: str = "include",
        card_type: str | None = None,
        min_cmc: float | None = None,
        max_cmc: float | None = None,
        set_code: str | None = None,
        rarity: str | None = None,
        legal_in: list[str] | None = None,
        subtype: str | None = None,
    ) -> dict[str, Any]:
        """Semantic search on card catalog using embeddings.

        Args:
            query: Natural language search query
            limit: Maximum number of results
            game_id: Optional game UUID to filter results
            min_similarity: Minimum similarity threshold (0.0-1.0)
            colors: Optional color filter (W,U,B,R,G,C)
            color_mode: Color matching mode (exact, include, any)
            card_type: Optional card type filter (creature, instant, criatura, etc.)
            min_cmc: Optional minimum CMC
            max_cmc: Optional maximum CMC
            set_code: Optional set code filter
            rarity: Optional rarity filter
            subtype: Optional tribe/subtype filter for Lairen (DRAGON, PIRATA, MAGO, etc.)

        Returns:
            Dict with 'items' list (canonical_name, similarity, oracle_text, etc.)
        """
        json_data: dict[str, Any] = {
            "query": query,
            "limit": limit,
            "min_similarity": min_similarity,
        }
        if game_id is not None:
            json_data["game_id"] = str(game_id)
        if colors:
            json_data["colors"] = colors
            json_data["color_mode"] = color_mode
        if card_type:
            json_data["card_type"] = card_type
        if min_cmc is not None:
            json_data["min_cmc"] = min_cmc
        if max_cmc is not None:
            json_data["max_cmc"] = max_cmc
        if set_code:
            json_data["set_code"] = set_code
        if rarity:
            json_data["rarity"] = rarity
        if legal_in:
            json_data["legal_in"] = legal_in
        if subtype:
            json_data["subtype"] = subtype

        return cast(dict[str, Any], await self.post(
            "/vector/search",
            json_data=json_data,
        ))

    async def semantic_search_in_collection(
        self,
        query: str,
        catalog_item_ids: list[str],
        limit: int = 20,
        game_id: UUID | None = None,
        min_similarity: float = 0.5,
    ) -> dict[str, Any]:
        """Semantic search restricted to a set of catalog item IDs.

        Args:
            query: Natural language search query
            catalog_item_ids: List of catalog item UUID strings to search within
            limit: Maximum number of results
            game_id: Optional game UUID to filter results
            min_similarity: Minimum similarity threshold (0.0-1.0)

        Returns:
            Dict with 'items' list (canonical_name, similarity, etc.)
        """
        json_data: dict[str, Any] = {
            "query": query,
            "catalog_item_ids": catalog_item_ids,
            "limit": limit,
            "min_similarity": min_similarity,
        }
        if game_id is not None:
            json_data["game_id"] = str(game_id)

        return cast(dict[str, Any], await self.post(
            "/vector/search-collection",
            json_data=json_data,
        ))

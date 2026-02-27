"""Vector Indexer Service client.

Provides HTTP client for communicating with the Vector Indexer Service.
Handles semantic search using embeddings.
"""

from typing import Any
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
    ) -> dict[str, Any]:
        """Semantic search on card catalog using embeddings.

        Args:
            query: Natural language search query
            limit: Maximum number of results
            game_id: Optional game UUID to filter results
            min_similarity: Minimum similarity threshold (0.0-1.0)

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

        return await self.post(
            "/vector/search",
            json_data=json_data,
        )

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

        return await self.post(
            "/vector/search-collection",
            json_data=json_data,
        )

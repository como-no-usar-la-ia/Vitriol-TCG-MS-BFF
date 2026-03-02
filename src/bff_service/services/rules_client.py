"""HTTP client for Rules Service."""

from typing import Any

from bff_service.config import get_settings
from bff_service.services.base_client import BaseServiceClient


class RulesServiceClient(BaseServiceClient):
    """HTTP client for Rules Service.

    Provides methods to interact with the Rule Engine endpoints:
    - List/get formats
    - Get banned cards
    - Validate decks
    - Check card legality
    """

    def __init__(self) -> None:
        """Initialize Rules Service client."""
        settings = get_settings()
        super().__init__(
            base_url=settings.rules_service_url,
            service_name="rules",
        )

    async def get_formats(self, game_code: str) -> dict[str, Any]:
        """Get all formats for a game.

        Args:
            game_code: Game code (e.g., "mtg", "lairen")

        Returns:
            Format list response with game and formats array
        """
        return await self.get(f"/rules/{game_code}/formats")

    async def get_format(self, game_code: str, format_code: str) -> dict[str, Any]:
        """Get format details.

        Args:
            game_code: Game code (e.g., "mtg")
            format_code: Format code (e.g., "standard", "commander")

        Returns:
            Format detail response
        """
        return await self.get(f"/rules/{game_code}/formats/{format_code}")

    async def get_banned_cards(self, game_code: str, format_code: str) -> dict[str, Any]:
        """Get banned cards for a format.

        Args:
            game_code: Game code (e.g., "mtg")
            format_code: Format code (e.g., "standard")

        Returns:
            Banned list response with banned cards array
        """
        return await self.get(f"/rules/{game_code}/banned/{format_code}")

    async def validate_deck(
        self,
        game_code: str,
        format_code: str,
        cards: list[dict[str, Any]],
        commander_name: str | None = None,
    ) -> dict[str, Any]:
        """Validate a deck against format rules.

        Args:
            game_code: Game code (e.g., "mtg")
            format_code: Format code (e.g., "commander")
            cards: List of card dicts with canonical_name, quantity, etc.
            commander_name: Optional commander name for Commander format

        Returns:
            Validation response with valid flag, errors, warnings, and stats
        """
        payload: dict[str, Any] = {
            "format_code": format_code,
            "cards": cards,
        }
        if commander_name:
            payload["commander_name"] = commander_name

        return await self.post(
            f"/rules/{game_code}/validate-deck",
            json_data=payload,
        )

    async def get_card_legality(self, game_code: str, card_name: str) -> dict[str, Any]:
        """Get legality of a card in all formats.

        Args:
            game_code: Game code (e.g., "mtg")
            card_name: Canonical card name

        Returns:
            Card legality response with legalities array per format
        """
        return await self.get(f"/rules/{game_code}/legality/{card_name}")

    async def health_check(self) -> dict[str, Any]:
        """Check service health.

        Returns:
            Health check response with timestamp
        """
        return await self.get("/health")


__all__ = ["RulesServiceClient"]

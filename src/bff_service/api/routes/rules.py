"""Rules Service proxy routes for BFF API Gateway."""

from typing import Annotated, Any

from fastapi import APIRouter, Path

from bff_service.api.dependencies import AuthCurrentUser
from bff_service.services.rules_client import RulesServiceClient

router = APIRouter(prefix="/rules", tags=["Rules"])

GameCode = Annotated[str, Path(max_length=50, pattern=r"^[a-z0-9_]+$")]
FormatCode = Annotated[str, Path(max_length=50, pattern=r"^[a-z0-9_]+$")]
CardName = Annotated[str, Path(max_length=200)]


@router.get(
    "/{game_code}/formats",
    summary="List formats for a game",
)
async def list_formats(
    game_code: GameCode,
    user: AuthCurrentUser,
) -> dict[str, Any]:
    """List all formats for a game from Rules Service.

    Args:
        game_code: Game code (e.g., "mtg", "lairen")
        user: Authenticated user from JWT

    Returns:
        Format list with game code and formats array
    """
    client = RulesServiceClient()
    try:
        return await client.get_formats(game_code)
    finally:
        await client.close()


@router.get(
    "/{game_code}/formats/{format_code}",
    summary="Get format details",
)
async def get_format_detail(
    game_code: GameCode,
    format_code: FormatCode,
    user: AuthCurrentUser,
) -> dict[str, Any]:
    """Get format details from Rules Service.

    Args:
        game_code: Game code (e.g., "mtg")
        format_code: Format code (e.g., "standard", "commander")
        user: Authenticated user from JWT

    Returns:
        Format detail with rules, banned count, etc.
    """
    client = RulesServiceClient()
    try:
        return await client.get_format(game_code, format_code)
    finally:
        await client.close()


@router.get(
    "/{game_code}/banned/{format_code}",
    summary="List banned cards for a format",
)
async def list_banned_cards(
    game_code: GameCode,
    format_code: FormatCode,
    user: AuthCurrentUser,
) -> dict[str, Any]:
    """List banned cards for a format from Rules Service.

    Args:
        game_code: Game code (e.g., "mtg")
        format_code: Format code (e.g., "standard")
        user: Authenticated user from JWT

    Returns:
        Banned list with cards array
    """
    client = RulesServiceClient()
    try:
        return await client.get_banned_cards(game_code, format_code)
    finally:
        await client.close()


@router.get(
    "/{game_code}/legality/{card_name}",
    summary="Get card legality in all formats",
)
async def get_card_legality(
    game_code: GameCode,
    card_name: CardName,
    user: AuthCurrentUser,
) -> dict[str, Any]:
    """Get legality of a card in all formats from Rules Service.

    Args:
        game_code: Game code (e.g., "mtg")
        card_name: Canonical card name
        user: Authenticated user from JWT

    Returns:
        Card legality response with legalities per format
    """
    client = RulesServiceClient()
    try:
        return await client.get_card_legality(game_code, card_name)
    finally:
        await client.close()


__all__ = ["router"]

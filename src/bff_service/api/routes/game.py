"""Game and Format reference routes for BFF API Gateway."""

from typing import TypedDict

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict
from sqlalchemy import text

from bff_service.api.dependencies import AuthCurrentUser
from bff_service.db import get_async_session

router = APIRouter()


# ── Config estática por game_code ────────────────────────────────────────────


class _GameConfig(TypedDict):
    colors: list[str]
    card_types: list[str]
    rarities: list[str]
    basic_lands: list[str]
    has_mana_cost: bool
    has_sideboard: bool
    has_commander: bool


_GAME_CONFIGS: dict[str, _GameConfig] = {
    "mtg": {
        "colors": ["W", "U", "B", "R", "G"],
        "card_types": [
            "Creature", "Instant", "Sorcery", "Enchantment",
            "Artifact", "Land", "Planeswalker", "Battle",
        ],
        "rarities": ["common", "uncommon", "rare", "mythic"],
        "basic_lands": ["Plains", "Island", "Swamp", "Mountain", "Forest"],
        "has_mana_cost": True,
        "has_sideboard": True,
        "has_commander": True,
    },
    "lairen": {
        "colors": [],
        "card_types": ["criatura", "hechizo", "artefacto", "encantamiento"],
        "rarities": ["common", "uncommon", "rare", "legendary"],
        "basic_lands": [],
        "has_mana_cost": False,
        "has_sideboard": False,
        "has_commander": False,
    },
}

_DEFAULT_CONFIG: _GameConfig = {
    "colors": [],
    "card_types": [],
    "rarities": [],
    "basic_lands": [],
    "has_mana_cost": False,
    "has_sideboard": False,
    "has_commander": False,
}


# ========================================
# Response Models
# ========================================


class GameResponse(BaseModel):
    """Game response."""

    id: str
    code: str
    name: str
    is_active: bool

    model_config = ConfigDict(from_attributes=True)


class GameFormatResponse(BaseModel):
    """Game format response."""

    id: str
    game_id: str
    code: str
    name: str
    is_active: bool

    model_config = ConfigDict(from_attributes=True)


class GameListResponse(BaseModel):
    """List of games."""

    items: list[GameResponse]


class FormatListResponse(BaseModel):
    """List of formats for a game."""

    items: list[GameFormatResponse]


class GameConfigResponse(BaseModel):
    """Static game configuration: colors, card types, rarities and feature flags."""

    game_id: str
    game_code: str
    colors: list[str]
    card_types: list[str]
    rarities: list[str]
    basic_lands: list[str]
    has_mana_cost: bool
    has_sideboard: bool
    has_commander: bool


# ========================================
# Endpoints
# ========================================


@router.get(
    "/games",
    response_model=GameListResponse,
    tags=["Games"],
    summary="List all games",
)
async def list_games(
    user: AuthCurrentUser,
) -> GameListResponse:
    """List all available games.

    Args:
        user: Authenticated user from JWT

    Returns:
        List of games
    """
    async with get_async_session() as session:
        result = await session.execute(
            text("SELECT id, code, name, is_active FROM game WHERE is_active = true ORDER BY name")
        )
        rows = result.fetchall()

        items = [
            GameResponse(
                id=str(row.id),
                code=row.code,
                name=row.name,
                is_active=row.is_active,
            )
            for row in rows
        ]

        return GameListResponse(items=items)


@router.get(
    "/games/{game_id}/formats",
    response_model=FormatListResponse,
    tags=["Games"],
    summary="List formats for a game",
)
async def list_game_formats(
    game_id: str,
    user: AuthCurrentUser,
) -> FormatListResponse:
    """List all formats for a specific game.

    Args:
        game_id: Game UUID
        user: Authenticated user from JWT

    Returns:
        List of formats for the game
    """
    async with get_async_session() as session:
        result = await session.execute(
            text("""
                SELECT id, game_id, code, name, is_active
                FROM game_format
                WHERE game_id = :game_id AND is_active = true
                ORDER BY name
            """),
            {"game_id": game_id},
        )
        rows = result.fetchall()

        items = [
            GameFormatResponse(
                id=str(row.id),
                game_id=str(row.game_id),
                code=row.code,
                name=row.name,
                is_active=row.is_active,
            )
            for row in rows
        ]

        return FormatListResponse(items=items)


@router.get(
    "/games/{game_id}/config",
    response_model=GameConfigResponse,
    tags=["Games"],
    summary="Get static game configuration",
)
async def get_game_config(
    game_id: str,
    user: AuthCurrentUser,
) -> GameConfigResponse:
    """Return static game configuration: colors, card types, rarities, feature flags.

    Args:
        game_id: Game UUID
        user: Authenticated user from JWT

    Returns:
        Static config for the game's code
    """
    async with get_async_session() as session:
        result = await session.execute(
            text("SELECT code FROM game WHERE id = :game_id"),
            {"game_id": game_id},
        )
        game_code = result.scalar_one_or_none()

    if game_code is None:
        raise HTTPException(status_code=404, detail="Game not found")

    cfg = _GAME_CONFIGS.get(game_code, _DEFAULT_CONFIG)
    return GameConfigResponse(
        game_id=game_id,
        game_code=game_code,
        **cfg,
    )


__all__ = ["router"]

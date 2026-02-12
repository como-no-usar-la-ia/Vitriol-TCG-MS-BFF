"""Game and Format reference routes for BFF API Gateway."""

from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict
from sqlalchemy import text

from bff_service.api.dependencies import AuthCurrentUser
from bff_service.db import get_async_session

router = APIRouter()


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


__all__ = ["router"]

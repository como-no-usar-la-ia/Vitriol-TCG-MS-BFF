"""Tests for Game and Format reference routes."""

from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from bff_service.api.dependencies import CurrentUser, get_current_user
from bff_service.api.routes.game import router as game_router


# ================================================================================
# Fixtures
# ================================================================================


@pytest.fixture
def mock_session():
    """Crear mock de AsyncSession."""
    session = AsyncMock()
    session.execute = AsyncMock()
    return session


@pytest.fixture
def app_with_auth(mock_user: CurrentUser) -> FastAPI:
    """Crear app de test con auth mockeada."""
    app = FastAPI()

    async def override_get_current_user():
        return mock_user

    app.dependency_overrides[get_current_user] = override_get_current_user
    app.include_router(game_router, prefix="/api/v1")

    return app


@pytest.fixture
def client(app_with_auth: FastAPI) -> TestClient:
    """Crear TestClient con auth."""
    return TestClient(app_with_auth)


# ================================================================================
# Helpers
# ================================================================================


def _make_row(**kwargs):
    """Crear mock de fila de DB con atributos accesibles."""
    row = MagicMock()
    for key, value in kwargs.items():
        setattr(row, key, value)
    return row


def _make_context_manager(session):
    """Crear async context manager que devuelve la session."""
    @asynccontextmanager
    async def cm():
        yield session

    return cm()


# ================================================================================
# List Games
# ================================================================================


class TestListGames:
    """Tests para GET /api/v1/games."""

    def test_list_games_success(self, client: TestClient, mock_session) -> None:
        """Lista juegos activos correctamente."""
        rows = [
            _make_row(
                id="550e8400-e29b-41d4-a716-446655440000",
                code="mtg",
                name="Magic: The Gathering",
                is_active=True,
            ),
            _make_row(
                id="660e8400-e29b-41d4-a716-446655440001",
                code="lairen",
                name="Lairen TCG",
                is_active=True,
            ),
        ]
        result_mock = MagicMock()
        result_mock.fetchall.return_value = rows
        mock_session.execute.return_value = result_mock

        with patch(
            "bff_service.api.routes.game.get_async_session",
            return_value=_make_context_manager(mock_session),
        ):
            response = client.get("/api/v1/games")

            assert response.status_code == 200
            data = response.json()
            assert len(data["items"]) == 2
            assert data["items"][0]["code"] == "mtg"
            assert data["items"][0]["name"] == "Magic: The Gathering"
            assert data["items"][1]["code"] == "lairen"

    def test_list_games_empty(self, client: TestClient, mock_session) -> None:
        """Sin juegos retorna lista vacía."""
        result_mock = MagicMock()
        result_mock.fetchall.return_value = []
        mock_session.execute.return_value = result_mock

        with patch(
            "bff_service.api.routes.game.get_async_session",
            return_value=_make_context_manager(mock_session),
        ):
            response = client.get("/api/v1/games")

            assert response.status_code == 200
            data = response.json()
            assert data["items"] == []

    def test_list_games_response_structure(
        self, client: TestClient, mock_session
    ) -> None:
        """Verifica estructura de la respuesta."""
        rows = [
            _make_row(
                id="550e8400-e29b-41d4-a716-446655440000",
                code="mtg",
                name="Magic: The Gathering",
                is_active=True,
            ),
        ]
        result_mock = MagicMock()
        result_mock.fetchall.return_value = rows
        mock_session.execute.return_value = result_mock

        with patch(
            "bff_service.api.routes.game.get_async_session",
            return_value=_make_context_manager(mock_session),
        ):
            response = client.get("/api/v1/games")

            data = response.json()
            item = data["items"][0]
            assert "id" in item
            assert "code" in item
            assert "name" in item
            assert "is_active" in item
            assert item["id"] == "550e8400-e29b-41d4-a716-446655440000"
            assert item["is_active"] is True


# ================================================================================
# List Game Formats
# ================================================================================


class TestListGameFormats:
    """Tests para GET /api/v1/games/{game_id}/formats."""

    def test_list_game_formats_success(
        self, client: TestClient, mock_session
    ) -> None:
        """Lista formatos de un juego."""
        game_id = "550e8400-e29b-41d4-a716-446655440000"
        rows = [
            _make_row(
                id="770e8400-e29b-41d4-a716-446655440010",
                game_id=game_id,
                code="standard",
                name="Standard",
                is_active=True,
            ),
            _make_row(
                id="770e8400-e29b-41d4-a716-446655440011",
                game_id=game_id,
                code="commander",
                name="Commander",
                is_active=True,
            ),
        ]
        result_mock = MagicMock()
        result_mock.fetchall.return_value = rows
        mock_session.execute.return_value = result_mock

        with patch(
            "bff_service.api.routes.game.get_async_session",
            return_value=_make_context_manager(mock_session),
        ):
            response = client.get(f"/api/v1/games/{game_id}/formats")

            assert response.status_code == 200
            data = response.json()
            assert len(data["items"]) == 2
            assert data["items"][0]["code"] == "standard"
            assert data["items"][1]["code"] == "commander"

    def test_list_game_formats_empty(
        self, client: TestClient, mock_session
    ) -> None:
        """Juego sin formatos retorna lista vacía."""
        result_mock = MagicMock()
        result_mock.fetchall.return_value = []
        mock_session.execute.return_value = result_mock

        with patch(
            "bff_service.api.routes.game.get_async_session",
            return_value=_make_context_manager(mock_session),
        ):
            response = client.get(
                "/api/v1/games/550e8400-e29b-41d4-a716-446655440000/formats"
            )

            assert response.status_code == 200
            data = response.json()
            assert data["items"] == []

    def test_list_game_formats_response_structure(
        self, client: TestClient, mock_session
    ) -> None:
        """Verifica estructura de respuesta de formatos."""
        game_id = "550e8400-e29b-41d4-a716-446655440000"
        rows = [
            _make_row(
                id="770e8400-e29b-41d4-a716-446655440010",
                game_id=game_id,
                code="commander",
                name="Commander",
                is_active=True,
            ),
        ]
        result_mock = MagicMock()
        result_mock.fetchall.return_value = rows
        mock_session.execute.return_value = result_mock

        with patch(
            "bff_service.api.routes.game.get_async_session",
            return_value=_make_context_manager(mock_session),
        ):
            response = client.get(f"/api/v1/games/{game_id}/formats")

            data = response.json()
            item = data["items"][0]
            assert "id" in item
            assert "game_id" in item
            assert "code" in item
            assert "name" in item
            assert "is_active" in item
            assert item["game_id"] == game_id
            assert item["is_active"] is True


# ================================================================================
# Get Game Config
# ================================================================================


class TestGetGameConfig:
    """Tests para GET /api/v1/games/{game_id}/config."""

    def test_get_game_config_mtg(self, client: TestClient, mock_session) -> None:
        """Retorna config completa para MTG."""
        game_id = "550e8400-e29b-41d4-a716-446655440000"
        result_mock = MagicMock()
        result_mock.scalar_one_or_none.return_value = "mtg"
        mock_session.execute.return_value = result_mock

        with patch(
            "bff_service.api.routes.game.get_async_session",
            return_value=_make_context_manager(mock_session),
        ):
            response = client.get(f"/api/v1/games/{game_id}/config")

            assert response.status_code == 200
            data = response.json()
            assert data["game_id"] == game_id
            assert data["game_code"] == "mtg"
            assert "W" in data["colors"]
            assert "U" in data["colors"]
            assert "B" in data["colors"]
            assert "R" in data["colors"]
            assert "G" in data["colors"]
            assert "Creature" in data["card_types"]
            assert "Instant" in data["card_types"]
            assert "Land" in data["card_types"]
            assert "common" in data["rarities"]
            assert "mythic" in data["rarities"]
            assert "Plains" in data["basic_lands"]
            assert "Island" in data["basic_lands"]
            assert data["has_mana_cost"] is True
            assert data["has_sideboard"] is True
            assert data["has_commander"] is True

    def test_get_game_config_lairen(self, client: TestClient, mock_session) -> None:
        """Retorna config de Lairen TCG."""
        game_id = "660e8400-e29b-41d4-a716-446655440001"
        result_mock = MagicMock()
        result_mock.scalar_one_or_none.return_value = "lairen"
        mock_session.execute.return_value = result_mock

        with patch(
            "bff_service.api.routes.game.get_async_session",
            return_value=_make_context_manager(mock_session),
        ):
            response = client.get(f"/api/v1/games/{game_id}/config")

            assert response.status_code == 200
            data = response.json()
            assert data["game_code"] == "lairen"
            assert data["colors"] == []
            assert data["basic_lands"] == []
            assert data["has_mana_cost"] is False
            assert data["has_sideboard"] is False
            assert data["has_commander"] is False
            assert "criatura" in data["card_types"]
            assert "hechizo" in data["card_types"]
            assert "common" in data["rarities"]
            assert "legendary" in data["rarities"]

    def test_get_game_config_unknown_game_code(
        self, client: TestClient, mock_session
    ) -> None:
        """Game existente con código desconocido retorna config vacía."""
        game_id = "770e8400-e29b-41d4-a716-446655440002"
        result_mock = MagicMock()
        result_mock.scalar_one_or_none.return_value = "unknown_game"
        mock_session.execute.return_value = result_mock

        with patch(
            "bff_service.api.routes.game.get_async_session",
            return_value=_make_context_manager(mock_session),
        ):
            response = client.get(f"/api/v1/games/{game_id}/config")

            assert response.status_code == 200
            data = response.json()
            assert data["game_code"] == "unknown_game"
            assert data["colors"] == []
            assert data["card_types"] == []
            assert data["rarities"] == []
            assert data["basic_lands"] == []
            assert data["has_mana_cost"] is False
            assert data["has_sideboard"] is False
            assert data["has_commander"] is False

    def test_get_game_config_not_found(
        self, client: TestClient, mock_session
    ) -> None:
        """Game inexistente retorna 404."""
        result_mock = MagicMock()
        result_mock.scalar_one_or_none.return_value = None
        mock_session.execute.return_value = result_mock

        with patch(
            "bff_service.api.routes.game.get_async_session",
            return_value=_make_context_manager(mock_session),
        ):
            response = client.get(
                "/api/v1/games/00000000-0000-0000-0000-000000000000/config"
            )

            assert response.status_code == 404

    def test_get_game_config_response_structure(
        self, client: TestClient, mock_session
    ) -> None:
        """Verifica que todos los campos __REDACTADO_AUTH__s estén presentes."""
        game_id = "550e8400-e29b-41d4-a716-446655440000"
        result_mock = MagicMock()
        result_mock.scalar_one_or_none.return_value = "mtg"
        mock_session.execute.return_value = result_mock

        with patch(
            "bff_service.api.routes.game.get_async_session",
            return_value=_make_context_manager(mock_session),
        ):
            response = client.get(f"/api/v1/games/{game_id}/config")

            data = response.json()
            required_fields = {
                "game_id", "game_code", "colors", "card_types",
                "rarities", "basic_lands", "has_mana_cost",
                "has_sideboard", "has_commander",
            }
            assert required_fields.issubset(data.keys())

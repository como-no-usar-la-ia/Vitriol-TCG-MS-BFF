"""Tests for Rules Service proxy routes."""

from unittest.mock import AsyncMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from bff_service.api.dependencies import CurrentUser, get_current_user
from bff_service.api.routes.rules import router as rules_router


# ================================================================================
# Fixtures
# ================================================================================


@pytest.fixture
def app_with_auth(mock_user: CurrentUser) -> FastAPI:
    """Crear app de test con rutas de rules y auth mockeada."""
    app = FastAPI()

    async def override_get_current_user():
        return mock_user

    app.dependency_overrides[get_current_user] = override_get_current_user
    app.include_router(rules_router, prefix="/api/v1")

    return app


@pytest.fixture
def client(app_with_auth: FastAPI) -> TestClient:
    """Crear TestClient con auth."""
    return TestClient(app_with_auth)


# ================================================================================
# List Formats
# ================================================================================


class TestListFormats:
    """Tests para GET /api/v1/rules/{game_code}/formats."""

    def test_list_formats_success(self, client: TestClient) -> None:
        """Lista formatos de un juego correctamente."""
        mock_response = {
            "game": "mtg",
            "formats": [
                {"code": "standard", "name": "Standard"},
                {"code": "commander", "name": "Commander"},
            ],
        }

        with patch(
            "bff_service.services.rules_client.RulesServiceClient.get_formats",
            new=AsyncMock(return_value=mock_response),
        ):
            response = client.get("/api/v1/rules/mtg/formats")

            assert response.status_code == 200
            data = response.json()
            assert data["game"] == "mtg"
            assert len(data["formats"]) == 2
            assert data["formats"][0]["code"] == "standard"

    def test_list_formats_closes_client(self, client: TestClient) -> None:
        """Verifica que se cierra el cliente después de la request."""
        with patch(
            "bff_service.services.rules_client.RulesServiceClient.get_formats",
            new=AsyncMock(return_value={"game": "mtg", "formats": []}),
        ), patch(
            "bff_service.services.rules_client.RulesServiceClient.close",
            new=AsyncMock(),
        ) as mock_close:
            client.get("/api/v1/rules/mtg/formats")

            mock_close.assert_called_once()


# ================================================================================
# Get Format Detail
# ================================================================================


class TestGetFormatDetail:
    """Tests para GET /api/v1/rules/{game_code}/formats/{format_code}."""

    def test_get_format_detail_success(self, client: TestClient) -> None:
        """Obtiene detalle de un formato."""
        mock_response = {
            "code": "commander",
            "name": "Commander",
            "game_code": "mtg",
            "min_deck_size": 100,
            "banned_count": 42,
        }

        with patch(
            "bff_service.services.rules_client.RulesServiceClient.get_format",
            new=AsyncMock(return_value=mock_response),
        ):
            response = client.get("/api/v1/rules/mtg/formats/commander")

            assert response.status_code == 200
            data = response.json()
            assert data["code"] == "commander"
            assert data["banned_count"] == 42


# ================================================================================
# List Banned Cards
# ================================================================================


class TestListBannedCards:
    """Tests para GET /api/v1/rules/{game_code}/banned/{format_code}."""

    def test_list_banned_cards_success(self, client: TestClient) -> None:
        """Lista cartas baneadas de un formato."""
        mock_response = {
            "game_code": "mtg",
            "format_code": "standard",
            "banned_cards": [
                {"name": "Oko, Thief of Crowns"},
                {"name": "Once Upon a Time"},
            ],
        }

        with patch(
            "bff_service.services.rules_client.RulesServiceClient.get_banned_cards",
            new=AsyncMock(return_value=mock_response),
        ):
            response = client.get("/api/v1/rules/mtg/banned/standard")

            assert response.status_code == 200
            data = response.json()
            assert len(data["banned_cards"]) == 2

    def test_list_banned_cards_empty(self, client: TestClient) -> None:
        """Formato sin cartas baneadas retorna lista vacía."""
        mock_response = {
            "game_code": "mtg",
            "format_code": "standard",
            "banned_cards": [],
        }

        with patch(
            "bff_service.services.rules_client.RulesServiceClient.get_banned_cards",
            new=AsyncMock(return_value=mock_response),
        ):
            response = client.get("/api/v1/rules/mtg/banned/standard")

            assert response.status_code == 200
            data = response.json()
            assert data["banned_cards"] == []


# ================================================================================
# Get Card Legality
# ================================================================================


class TestGetCardLegality:
    """Tests para GET /api/v1/rules/{game_code}/legality/{card_name}."""

    def test_get_card_legality_success(self, client: TestClient) -> None:
        """Obtiene legalidad de una carta en todos los formatos."""
        mock_response = {
            "card_name": "Lightning Bolt",
            "legalities": [
                {"format": "standard", "legal": False},
                {"format": "commander", "legal": True},
            ],
        }

        with patch(
            "bff_service.services.rules_client.RulesServiceClient.get_card_legality",
            new=AsyncMock(return_value=mock_response),
        ):
            response = client.get("/api/v1/rules/mtg/legality/Lightning%20Bolt")

            assert response.status_code == 200
            data = response.json()
            assert data["card_name"] == "Lightning Bolt"
            assert len(data["legalities"]) == 2


# ================================================================================
# Validación de parámetros
# ================================================================================


class TestParameterValidation:
    """Tests de validación de parámetros en rutas."""

    def test_invalid_game_code_pattern(self, client: TestClient) -> None:
        """game_code con caracteres inválidos retorna 422."""
        # Uppercase no cumple con pattern ^[a-z0-9_]+$
        response = client.get("/api/v1/rules/MTG/formats")

        assert response.status_code == 422

    def test_valid_game_code_lowercase(self, client: TestClient) -> None:
        """game_code válido en minúsculas funciona."""
        with patch(
            "bff_service.services.rules_client.RulesServiceClient.get_formats",
            new=AsyncMock(return_value={"game": "mtg", "formats": []}),
        ):
            response = client.get("/api/v1/rules/mtg/formats")

            assert response.status_code == 200

    def test_valid_game_code_with_underscore(self, client: TestClient) -> None:
        """game_code con underscore funciona."""
        with patch(
            "bff_service.services.rules_client.RulesServiceClient.get_formats",
            new=AsyncMock(return_value={"game": "game_v2", "formats": []}),
        ):
            response = client.get("/api/v1/rules/game_v2/formats")

            assert response.status_code == 200


# ================================================================================
# Error paths
# ================================================================================


class TestErrorPaths:
    """Tests de manejo de errores."""

    def test_auth_required_without_token(self) -> None:
        """Sin token de auth, las rutas protegidas rechazan la request."""
        # App sin override de auth — el middleware JWT rechaza
        from bff_service.main import create_app

        bare_app = create_app()
        with TestClient(bare_app) as bare_client:
            response = bare_client.get("/api/v1/rules/mtg/formats")
            # El middleware JWT devuelve 401 sin token válido
            assert response.status_code in (401, 403)

    def test_invalid_format_code_returns_422(self, client: TestClient) -> None:
        """format_code con caracteres inválidos retorna 422."""
        response = client.get("/api/v1/rules/mtg/formats/INVALID_FORMAT")

        assert response.status_code == 422

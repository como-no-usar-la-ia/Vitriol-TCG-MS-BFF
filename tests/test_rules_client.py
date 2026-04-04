"""Tests for Rules Service client."""

from unittest.mock import AsyncMock, patch

import pytest

from bff_service.services.base_client import (
    BadRequestError,
    NotFoundError,
    ServiceTimeoutError,
    ServiceUnavailableError,
)
from bff_service.services.rules_client import RulesServiceClient


@pytest.fixture
def rules_client() -> RulesServiceClient:
    """Crear instancia de RulesServiceClient."""
    return RulesServiceClient()


class TestGetFormats:
    """Tests para get_formats()."""

    @pytest.mark.asyncio
    async def test_get_formats_success(self, rules_client: RulesServiceClient) -> None:
        """Lista formatos de un juego correctamente."""
        expected = {
            "game": "mtg",
            "formats": [
                {"code": "standard", "name": "Standard"},
                {"code": "commander", "name": "Commander"},
            ],
        }

        with patch.object(
            rules_client, "_request", new=AsyncMock(return_value=expected)
        ):
            result = await rules_client.get_formats("mtg")

            assert result["game"] == "mtg"
            assert len(result["formats"]) == 2

    @pytest.mark.asyncio
    async def test_get_formats_calls_correct_path(
        self, rules_client: RulesServiceClient
    ) -> None:
        """Verifica que llama al path correcto."""
        with patch.object(
            rules_client, "_request", new=AsyncMock(return_value={})
        ) as mock_request:
            await rules_client.get_formats("mtg")

            args, kwargs = mock_request.call_args
            assert args == ("GET", "/rules/mtg/formats")

    @pytest.mark.asyncio
    async def test_get_formats_not_found(
        self, rules_client: RulesServiceClient
    ) -> None:
        """Juego inexistente lanza NotFoundError."""
        with patch.object(
            rules_client,
            "_request",
            new=AsyncMock(side_effect=NotFoundError("Game not found", "rules")),
        ):
            with pytest.raises(NotFoundError):
                await rules_client.get_formats("nonexistent")


class TestGetFormat:
    """Tests para get_format()."""

    @pytest.mark.asyncio
    async def test_get_format_success(self, rules_client: RulesServiceClient) -> None:
        """Obtiene detalle de un formato."""
        expected = {
            "code": "commander",
            "name": "Commander",
            "game_code": "mtg",
            "min_deck_size": 100,
            "banned_count": 42,
        }

        with patch.object(
            rules_client, "_request", new=AsyncMock(return_value=expected)
        ):
            result = await rules_client.get_format("mtg", "commander")

            assert result["code"] == "commander"
            assert result["banned_count"] == 42

    @pytest.mark.asyncio
    async def test_get_format_calls_correct_path(
        self, rules_client: RulesServiceClient
    ) -> None:
        """Verifica path con game_code y format_code."""
        with patch.object(
            rules_client, "_request", new=AsyncMock(return_value={})
        ) as mock_request:
            await rules_client.get_format("mtg", "standard")

            args, kwargs = mock_request.call_args
            assert args == ("GET", "/rules/mtg/formats/standard")


class TestGetBannedCards:
    """Tests para get_banned_cards()."""

    @pytest.mark.asyncio
    async def test_get_banned_cards_success(
        self, rules_client: RulesServiceClient
    ) -> None:
        """Lista cartas baneadas de un formato."""
        expected = {
            "game_code": "mtg",
            "format_code": "standard",
            "banned_cards": [
                {"name": "Oko, Thief of Crowns"},
                {"name": "Once Upon a Time"},
            ],
        }

        with patch.object(
            rules_client, "_request", new=AsyncMock(return_value=expected)
        ):
            result = await rules_client.get_banned_cards("mtg", "standard")

            assert len(result["banned_cards"]) == 2
            assert result["banned_cards"][0]["name"] == "Oko, Thief of Crowns"

    @pytest.mark.asyncio
    async def test_get_banned_cards_calls_correct_path(
        self, rules_client: RulesServiceClient
    ) -> None:
        """Verifica path correcto para banned cards."""
        with patch.object(
            rules_client, "_request", new=AsyncMock(return_value={})
        ) as mock_request:
            await rules_client.get_banned_cards("mtg", "standard")

            args, kwargs = mock_request.call_args
            assert args == ("GET", "/rules/mtg/banned/standard")


class TestValidateDeck:
    """Tests para validate_deck()."""

    @pytest.mark.asyncio
    async def test_validate_deck_valid(
        self, rules_client: RulesServiceClient
    ) -> None:
        """Mazo válido pasa la validación."""
        expected = {
            "valid": True,
            "errors": [],
            "warnings": [],
            "stats": {"total_cards": 100, "unique_cards": 65},
        }
        cards = [
            {"canonical_name": "Lightning Bolt", "quantity": 4},
            {"canonical_name": "Mountain", "quantity": 20},
        ]

        with patch.object(
            rules_client, "_request", new=AsyncMock(return_value=expected)
        ):
            result = await rules_client.validate_deck("mtg", "commander", cards)

            assert result["valid"] is True
            assert result["stats"]["total_cards"] == 100

    @pytest.mark.asyncio
    async def test_validate_deck_with_commander(
        self, rules_client: RulesServiceClient
    ) -> None:
        """Validación con comandante envía commander_name en payload."""
        cards = [{"canonical_name": "Lightning Bolt", "quantity": 1}]

        with patch.object(
            rules_client, "_request", new=AsyncMock(return_value={"valid": True})
        ) as mock_request:
            await rules_client.validate_deck(
                "mtg", "commander", cards, commander_name="Atraxa"
            )

            call_kwargs = mock_request.call_args.kwargs
            assert call_kwargs["json_data"]["commander_name"] == "Atraxa"
            assert call_kwargs["json_data"]["format_code"] == "commander"
            assert len(call_kwargs["json_data"]["cards"]) == 1

    @pytest.mark.asyncio
    async def test_validate_deck_without_commander(
        self, rules_client: RulesServiceClient
    ) -> None:
        """Sin comandante no envía commander_name en payload."""
        cards = [{"canonical_name": "Lightning Bolt", "quantity": 4}]

        with patch.object(
            rules_client, "_request", new=AsyncMock(return_value={"valid": True})
        ) as mock_request:
            await rules_client.validate_deck("mtg", "standard", cards)

            call_kwargs = mock_request.call_args.kwargs
            assert "commander_name" not in call_kwargs["json_data"]

    @pytest.mark.asyncio
    async def test_validate_deck_calls_correct_path(
        self, rules_client: RulesServiceClient
    ) -> None:
        """Verifica path y método POST para validación."""
        with patch.object(
            rules_client, "_request", new=AsyncMock(return_value={})
        ) as mock_request:
            await rules_client.validate_deck("mtg", "commander", [])

            mock_request.assert_called_once()
            assert mock_request.call_args.kwargs["json_data"]["format_code"] == "commander"

    @pytest.mark.asyncio
    async def test_validate_deck_invalid(
        self, rules_client: RulesServiceClient
    ) -> None:
        """Mazo inválido retorna errores."""
        expected = {
            "valid": False,
            "errors": [{"code": "too_few_cards", "message": "Deck has 80 cards, minimum is 100"}],
            "warnings": [],
        }

        with patch.object(
            rules_client, "_request", new=AsyncMock(return_value=expected)
        ):
            result = await rules_client.validate_deck("mtg", "commander", [])

            assert result["valid"] is False
            assert len(result["errors"]) == 1


class TestGetCardLegality:
    """Tests para get_card_legality()."""

    @pytest.mark.asyncio
    async def test_get_card_legality_success(
        self, rules_client: RulesServiceClient
    ) -> None:
        """Obtiene legalidad de una carta en todos los formatos."""
        expected = {
            "card_name": "Lightning Bolt",
            "legalities": [
                {"format": "standard", "legal": False},
                {"format": "commander", "legal": True},
            ],
        }

        with patch.object(
            rules_client, "_request", new=AsyncMock(return_value=expected)
        ):
            result = await rules_client.get_card_legality("mtg", "Lightning Bolt")

            assert result["card_name"] == "Lightning Bolt"
            assert len(result["legalities"]) == 2

    @pytest.mark.asyncio
    async def test_get_card_legality_calls_correct_path(
        self, rules_client: RulesServiceClient
    ) -> None:
        """Verifica path con nombre de carta."""
        with patch.object(
            rules_client, "_request", new=AsyncMock(return_value={})
        ) as mock_request:
            await rules_client.get_card_legality("mtg", "Lightning Bolt")

            args, kwargs = mock_request.call_args
            assert args == ("GET", "/rules/mtg/legality/Lightning Bolt")


class TestHealthCheck:
    """Tests para health_check()."""

    @pytest.mark.asyncio
    async def test_health_check_healthy(
        self, rules_client: RulesServiceClient
    ) -> None:
        """Health check retorna estado healthy."""
        with patch.object(
            rules_client,
            "_request",
            new=AsyncMock(return_value={"status": "healthy"}),
        ):
            result = await rules_client.health_check()

            assert result["status"] == "healthy"

    @pytest.mark.asyncio
    async def test_health_check_calls_correct_path(
        self, rules_client: RulesServiceClient
    ) -> None:
        """Verifica que llama a /health."""
        with patch.object(
            rules_client, "_request", new=AsyncMock(return_value={})
        ) as mock_request:
            await rules_client.health_check()

            args, kwargs = mock_request.call_args
            assert args == ("GET", "/health")


class TestErrorHandling:
    """Tests de manejo de errores del cliente."""

    @pytest.mark.asyncio
    async def test_timeout_error(self, rules_client: RulesServiceClient) -> None:
        """Timeout del servicio lanza ServiceTimeoutError."""
        with patch.object(
            rules_client,
            "_request",
            new=AsyncMock(side_effect=ServiceTimeoutError("Timeout", "rules")),
        ):
            with pytest.raises(ServiceTimeoutError):
                await rules_client.get_formats("mtg")

    @pytest.mark.asyncio
    async def test_service_unavailable(
        self, rules_client: RulesServiceClient
    ) -> None:
        """Servicio no disponible lanza ServiceUnavailableError."""
        with patch.object(
            rules_client,
            "_request",
            new=AsyncMock(
                side_effect=ServiceUnavailableError("Connection refused", "rules")
            ),
        ):
            with pytest.raises(ServiceUnavailableError):
                await rules_client.get_formats("mtg")

    @pytest.mark.asyncio
    async def test_bad_request_error(
        self, rules_client: RulesServiceClient
    ) -> None:
        """Bad request del servicio lanza BadRequestError."""
        with patch.object(
            rules_client,
            "_request",
            new=AsyncMock(
                side_effect=BadRequestError("Invalid game code", "rules")
            ),
        ):
            with pytest.raises(BadRequestError):
                await rules_client.get_formats("INVALID")

"""Tests del motor de generación de PDF de proxies."""

import io
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bff_service.services.proxy_generator import (
    ProxyCard,
    ProxyGenerator,
    ProxyGeneratorOptions,
    cards_from_deck_response,
)


# ================================================================================
# Fixtures
# ================================================================================


def make_card(
    name: str = "Lightning Bolt",
    quantity: int = 4,
    image_uri: str | None = None,
    is_sideboard: bool = False,
) -> ProxyCard:
    return ProxyCard(
        card_name=name,
        quantity=quantity,
        image_uri=image_uri,
        is_sideboard=is_sideboard,
    )


# ================================================================================
# cards_from_deck_response
# ================================================================================


class TestCardsFromDeckResponse:
    def test_convierte_lista_vacia(self) -> None:
        assert cards_from_deck_response([]) == []

    def test_convierte_deck_cards(self) -> None:
        raw = [
            {
                "card_name": "Lightning Bolt",
                "quantity": 4,
                "image_uri": "https://img/bolt.jpg",
                "proxy_image_uri": None,
                "is_sideboard": False,
            },
            {
                "card_name": "Island",
                "quantity": 20,
                "image_uri": None,
                "proxy_image_uri": None,
                "is_sideboard": False,
            },
        ]
        result = cards_from_deck_response(raw)
        assert len(result) == 2
        assert result[0].card_name == "Lightning Bolt"
        assert result[0].quantity == 4
        assert result[0].image_uri == "https://img/bolt.jpg"
        assert result[1].card_name == "Island"

    def test_usa_proxy_image_uri(self) -> None:
        raw = [
            {
                "card_name": "Counterspell",
                "quantity": 2,
                "image_uri": "https://img/original.jpg",
                "proxy_image_uri": "https://img/proxy.jpg",
                "is_sideboard": False,
            }
        ]
        result = cards_from_deck_response(raw)
        assert result[0].proxy_image_uri == "https://img/proxy.jpg"


# ================================================================================
# ProxyGenerator.generate — sin imágenes (placeholder)
# ================================================================================


class TestProxyGeneratorPlaceholder:
    @pytest.mark.asyncio
    async def test_genera_pdf_vacio_sin_cartas(self) -> None:
        gen = ProxyGenerator()
        result = await gen.generate(cards=[])
        assert isinstance(result, bytes)
        assert len(result) > 0
        # PDF empieza con el magic header
        assert result[:4] == b"%PDF"
        await gen.close()

    @pytest.mark.asyncio
    async def test_genera_pdf_con_placeholders(self) -> None:
        """Sin image_uri se generan placeholders con el nombre de la carta."""
        cards = [make_card("Lightning Bolt", quantity=1)]
        gen = ProxyGenerator()
        result = await gen.generate(cards=cards)
        assert result[:4] == b"%PDF"
        await gen.close()

    @pytest.mark.asyncio
    async def test_expande_por_quantity(self) -> None:
        """quantity=4 debe generar 4 celdas en el PDF."""
        cards = [make_card("Counterspell", quantity=4)]
        gen = ProxyGenerator()

        # Interceptamos _build_pdf para contar cartas expandidas
        expanded_counts = []

        original_build = gen._build_pdf

        def capture_build(expanded_cards: list, image_data: dict) -> bytes:
            expanded_counts.append(len(expanded_cards))
            return original_build(expanded_cards, image_data)

        gen._build_pdf = capture_build  # type: ignore[method-assign]

        await gen.generate(cards=cards)
        assert expanded_counts[0] == 4
        await gen.close()

    @pytest.mark.asyncio
    async def test_excluye_sideboard_por_defecto(self) -> None:
        cards = [
            make_card("Lightning Bolt", quantity=1, is_sideboard=False),
            make_card("Pyroclasm", quantity=2, is_sideboard=True),
        ]
        gen = ProxyGenerator()
        expanded_counts = []
        original_build = gen._build_pdf

        def capture_build(expanded_cards: list, image_data: dict) -> bytes:
            expanded_counts.append(len(expanded_cards))
            return original_build(expanded_cards, image_data)

        gen._build_pdf = capture_build  # type: ignore[method-assign]
        await gen.generate(cards=cards)
        # Solo Lightning Bolt (1), Pyroclasm excluido
        assert expanded_counts[0] == 1
        await gen.close()

    @pytest.mark.asyncio
    async def test_include_sideboard_cuando_se_pide(self) -> None:
        cards = [
            make_card("Lightning Bolt", quantity=1, is_sideboard=False),
            make_card("Pyroclasm", quantity=2, is_sideboard=True),
        ]
        gen = ProxyGenerator()
        expanded_counts = []
        original_build = gen._build_pdf

        def capture_build(expanded_cards: list, image_data: dict) -> bytes:
            expanded_counts.append(len(expanded_cards))
            return original_build(expanded_cards, image_data)

        gen._build_pdf = capture_build  # type: ignore[method-assign]
        await gen.generate(
            cards=cards,
            options=ProxyGeneratorOptions(include_sideboard=True),
        )
        # Lightning Bolt (1) + Pyroclasm (2) = 3
        assert expanded_counts[0] == 3
        await gen.close()

    @pytest.mark.asyncio
    async def test_copies_override(self) -> None:
        """copies_override=1 genera 1 copia por carta independiente de quantity."""
        cards = [make_card("Shock", quantity=4)]
        gen = ProxyGenerator()
        expanded_counts = []
        original_build = gen._build_pdf

        def capture_build(expanded_cards: list, image_data: dict) -> bytes:
            expanded_counts.append(len(expanded_cards))
            return original_build(expanded_cards, image_data)

        gen._build_pdf = capture_build  # type: ignore[method-assign]
        await gen.generate(cards=cards, options=ProxyGeneratorOptions(copies_override=1))
        assert expanded_counts[0] == 1
        await gen.close()


# ================================================================================
# ProxyGenerator._fetch_images
# ================================================================================


class TestFetchImages:
    @pytest.mark.asyncio
    async def test_descarga_imagen_exitosa(self) -> None:
        """Simula descarga exitosa de una imagen válida."""
        from PIL import Image as PILImage

        # Genera una imagen PNG válida de 1x1 en memoria
        buf = io.BytesIO()
        PILImage.new("RGB", (1, 1), color=(255, 0, 0)).save(buf, format="PNG")
        png_bytes = buf.getvalue()

        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.content = png_bytes

        mock_client = AsyncMock()
        mock_client.get = AsyncMock(return_value=mock_response)

        gen = ProxyGenerator(http_client=mock_client)
        cards = [make_card(image_uri="https://img/card.png")]
        result = await gen._fetch_images(cards)

        assert "https://img/card.png" in result
        assert result["https://img/card.png"] == png_bytes

    @pytest.mark.asyncio
    async def test_maneja_error_http(self) -> None:
        """HTTP 404 resulta en None para esa URL."""
        mock_response = MagicMock()
        mock_response.status_code = 404

        mock_client = AsyncMock()
        mock_client.get = AsyncMock(return_value=mock_response)

        gen = ProxyGenerator(http_client=mock_client)
        cards = [make_card(image_uri="https://img/missing.png")]
        result = await gen._fetch_images(cards)

        assert result.get("https://img/missing.png") is None

    @pytest.mark.asyncio
    async def test_usa_cache_para_url_repetida(self) -> None:
        """La misma URL no se descarga dos veces."""
        png_bytes = b"fake_image_data"

        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.content = png_bytes

        mock_client = AsyncMock()
        mock_client.get = AsyncMock(return_value=mock_response)

        gen = ProxyGenerator(http_client=mock_client)

        # Primera vez forzamos la imagen en caché directamente
        gen._image_cache["https://img/cached.png"] = png_bytes

        cards = [
            make_card(image_uri="https://img/cached.png"),
            make_card(image_uri="https://img/cached.png"),
        ]
        result = await gen._fetch_images(cards)

        # No se hizo ninguna llamada HTTP (ya estaba en caché)
        mock_client.get.assert_not_called()
        assert result["https://img/cached.png"] == png_bytes

    @pytest.mark.asyncio
    async def test_sin_image_uri_no_descarga(self) -> None:
        mock_client = AsyncMock()
        gen = ProxyGenerator(http_client=mock_client)
        cards = [make_card(image_uri=None)]
        result = await gen._fetch_images(cards)
        assert result == {}
        mock_client.get.assert_not_called()

"""Motor de generación de PDF de proxies para mazos.

Genera un PDF imprimible con las cartas del mazo en formato proxy.
Cada carta ocupa un espacio de 63×88mm (tamaño estándar TCG).
El layout por defecto es 3×3 cartas por página (A4 con márgenes).
"""

import io
import logging
from dataclasses import dataclass
from typing import Any

import httpx
from fpdf import FPDF
from PIL import Image

logger = logging.getLogger(__name__)

# Medidas en mm
CARD_WIDTH_MM = 63.0
CARD_HEIGHT_MM = 88.0
PAGE_MARGIN_MM = 10.0
CARD_GAP_MM = 2.0

# Grilla 3×3 en A4 (210×297mm) con márgenes de 10mm
CARDS_PER_ROW = 3
CARDS_PER_COL = 3
CARDS_PER_PAGE = CARDS_PER_ROW * CARDS_PER_COL


@dataclass
class ProxyCard:
    """Carta a imprimir en el proxy PDF."""

    card_name: str
    quantity: int
    image_uri: str | None = None
    proxy_image_uri: str | None = None  # Arte alternativo preferido
    is_sideboard: bool = False


@dataclass
class ProxyGeneratorOptions:
    """Opciones de generación del PDF."""

    include_sideboard: bool = False
    card_back_url: str | None = None
    # Cuántas copias físicas por carta del deck (proxy usa quantity del DeckCard)
    copies_override: int | None = None


class ProxyGenerator:
    """Genera PDFs de proxies para mazos de cartas TCG."""

    def __init__(self, http_client: httpx.AsyncClient | None = None) -> None:
        self._client = http_client or httpx.AsyncClient(timeout=10.0)
        # Caché de imágenes descargadas: url → bytes JPEG
        self._image_cache: dict[str, bytes] = {}

    async def generate(
        self,
        cards: list[ProxyCard],
        options: ProxyGeneratorOptions | None = None,
    ) -> bytes:
        """Genera el PDF de proxies y retorna los bytes.

        Args:
            cards: Lista de cartas a incluir en el PDF
            options: Opciones de generación

        Returns:
            Bytes del PDF generado
        """
        opts = options or ProxyGeneratorOptions()

        # Filtrar sideboard si no se incluye
        if not opts.include_sideboard:
            cards = [c for c in cards if not c.is_sideboard]

        if not cards:
            return self._generate_empty_pdf()

        # Expandir por quantity (ej: 4x Lightning Bolt → 4 celdas)
        expanded: list[ProxyCard] = []
        for card in cards:
            qty = opts.copies_override if opts.copies_override else card.quantity
            for _ in range(qty):
                expanded.append(card)

        # Descargar imágenes en paralelo
        image_data = await self._fetch_images(expanded)

        # Generar PDF
        return self._build_pdf(expanded, image_data)

    async def _fetch_images(
        self,
        cards: list[ProxyCard],
    ) -> dict[str, bytes | None]:
        """Descarga imágenes de cartas en batch. Retorna url → bytes."""
        # Recolectar URLs únicas
        urls: set[str] = set()
        for card in cards:
            url = card.proxy_image_uri or card.image_uri
            if url:
                urls.add(url)

        results: dict[str, bytes | None] = {}
        for url in urls:
            if url in self._image_cache:
                results[url] = self._image_cache[url]
                continue
            try:
                resp = await self._client.get(url, follow_redirects=True)
                if resp.status_code == 200:
                    img_bytes = resp.content
                    # Validar que sea imagen válida
                    Image.open(io.BytesIO(img_bytes)).verify()
                    self._image_cache[url] = img_bytes
                    results[url] = img_bytes
                else:
                    logger.warning(f"No se pudo descargar imagen {url}: HTTP {resp.status_code}")
                    results[url] = None
            except Exception as exc:
                logger.warning(f"Error descargando imagen {url}: {exc}")
                results[url] = None

        return results

    def _build_pdf(
        self,
        cards: list[ProxyCard],
        image_data: dict[str, bytes | None],
    ) -> bytes:
        """Construye el PDF con fpdf2."""
        pdf = FPDF(orientation="P", unit="mm", format="A4")
        pdf.set_auto_page_break(auto=False)
        pdf.set_margins(PAGE_MARGIN_MM, PAGE_MARGIN_MM, PAGE_MARGIN_MM)

        for i, card in enumerate(cards):
            # Nueva página cada CARDS_PER_PAGE cartas
            if i % CARDS_PER_PAGE == 0:
                pdf.add_page()
                self._draw_watermark(pdf)

            # Posición en la grilla
            pos_in_page = i % CARDS_PER_PAGE
            col = pos_in_page % CARDS_PER_ROW
            row = pos_in_page // CARDS_PER_ROW

            x = PAGE_MARGIN_MM + col * (CARD_WIDTH_MM + CARD_GAP_MM)
            y = PAGE_MARGIN_MM + row * (CARD_HEIGHT_MM + CARD_GAP_MM)

            self._draw_card(pdf, card, image_data, x, y)

        output = pdf.output()
        return bytes(output)

    def _draw_card(
        self,
        pdf: FPDF,
        card: ProxyCard,
        image_data: dict[str, bytes | None],
        x: float,
        y: float,
    ) -> None:
        """Dibuja una carta en la posición (x, y) del PDF."""
        # Marco de la carta
        pdf.set_draw_color(100, 100, 100)
        pdf.set_line_width(0.3)
        pdf.rect(x, y, CARD_WIDTH_MM, CARD_HEIGHT_MM)

        url = card.proxy_image_uri or card.image_uri
        img_bytes = image_data.get(url) if url else None

        if img_bytes:
            self._draw_card_image(pdf, img_bytes, x, y)
        else:
            self._draw_card_placeholder(pdf, card, x, y)

    def _draw_card_image(
        self,
        pdf: FPDF,
        img_bytes: bytes,
        x: float,
        y: float,
    ) -> None:
        """Dibuja la imagen de la carta en el PDF."""
        try:
            # fpdf2 acepta file-like objects
            img_io = io.BytesIO(img_bytes)
            pdf.image(img_io, x=x, y=y, w=CARD_WIDTH_MM, h=CARD_HEIGHT_MM)
        except Exception as exc:
            logger.warning(f"Error insertando imagen en PDF: {exc}")
            # Dibuja rectángulo gris como fallback
            pdf.set_fill_color(200, 200, 200)
            pdf.rect(x, y, CARD_WIDTH_MM, CARD_HEIGHT_MM, style="F")

    def _draw_card_placeholder(
        self,
        pdf: FPDF,
        card: ProxyCard,
        x: float,
        y: float,
    ) -> None:
        """Dibuja un placeholder cuando no hay imagen disponible."""
        # Fondo gris claro
        pdf.set_fill_color(230, 230, 230)
        pdf.rect(x, y, CARD_WIDTH_MM, CARD_HEIGHT_MM, style="F")

        # Nombre de la carta centrado
        pdf.set_font("Helvetica", size=8)
        pdf.set_text_color(30, 30, 30)
        pdf.set_xy(x + 2, y + CARD_HEIGHT_MM / 2 - 5)
        pdf.multi_cell(w=CARD_WIDTH_MM - 4, h=5, text=card.card_name, align="C")

    def _draw_watermark(self, pdf: FPDF) -> None:
        """Dibuja la marca de agua 'Vitriol TCG' en el pie de página."""
        pdf.set_font("Helvetica", style="I", size=7)
        pdf.set_text_color(180, 180, 180)
        pdf.set_xy(0, 290)
        pdf.cell(210, 5, "Vitriol TCG", align="C")
        pdf.set_text_color(0, 0, 0)

    def _generate_empty_pdf(self) -> bytes:
        """Genera un PDF vacío cuando no hay cartas."""
        pdf = FPDF()
        pdf.add_page()
        pdf.set_font("Helvetica", size=12)
        pdf.cell(0, 10, "No hay cartas para generar proxies.", align="C")
        return bytes(pdf.output())

    async def close(self) -> None:
        """Cierra el cliente HTTP si fue creado internamente."""
        await self._client.aclose()


def cards_from_deck_response(deck_cards: list[dict[str, Any]]) -> list[ProxyCard]:
    """Convierte la respuesta del Library Service en ProxyCards."""
    return [
        ProxyCard(
            card_name=dc.get("card_name", "Unknown"),
            quantity=dc.get("quantity", 1),
            image_uri=dc.get("image_uri"),
            proxy_image_uri=dc.get("proxy_image_uri"),
            is_sideboard=dc.get("is_sideboard", False),
        )
        for dc in deck_cards
    ]


__all__ = [
    "ProxyGenerator",
    "ProxyCard",
    "ProxyGeneratorOptions",
    "cards_from_deck_response",
]

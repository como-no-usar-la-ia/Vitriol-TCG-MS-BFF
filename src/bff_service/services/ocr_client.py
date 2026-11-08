"""OCR Service client.

Provides HTTP client for communicating with the OCR Service.
Handles card image text extraction for the scan feature.
"""

from typing import Any
from uuid import UUID

from structlog import get_logger

from bff_service.config import get_settings
from bff_service.services.base_client import BaseServiceClient

logger = get_logger(__name__)


class OCRServiceClient(BaseServiceClient):
    """HTTP client for OCR Service.

    Provides methods for:
    - Extracting text from card images
    - Health checks
    """

    def __init__(self) -> None:
        """Initialize OCR Service client."""
        settings = get_settings()
        super().__init__(
            base_url=settings.ocr_service_url,
            service_name="ocr",
        )

    async def extract_text(
        self,
        image: str,
        *,
        region: str = "auto",
        game: str | None = None,
        card_quad: list[list[float]] | None = None,
        tenant_id: UUID | str | None = None,
        user_id: UUID | str | None = None,
    ) -> dict[str, Any]:
        """Extract text from a card image.

        Args:
            image: Base64-encoded image data URL (data:image/jpeg;base64,...)
            region: Region to focus on ("top", "full", "auto")
            game: Game identifier ("mtg", "lairen", etc.) for game-specific parsing
            card_quad: Contorno de la carta (4 puntos [x, y] en píxeles de la
                imagen enviada) detectado on-device por el cliente; None si no
                hay detección (clientes viejos o captura sin carta localizada)
            tenant_id: Tenant ID for multi-tenancy
            user_id: User ID for context

        Returns:
            OCR response with:
            - text: Best extracted text (card name)
            - confidence: Confidence score (0-1)
            - processing_time_ms: Processing time in milliseconds
            - candidates: List of all text candidates
            - region_used: Region that was processed
            - image_dimensions: Original image dimensions
            - card_detected: True si la carta fue localizada y recortada

        Raises:
            BadRequestError: Invalid image data
            ServiceClientError: Other service errors
        """
        json_data: dict[str, Any] = {
            "image": image,
            "region": region,
        }
        if game:
            json_data["game"] = game
        if card_quad:
            json_data["card_quad"] = card_quad

        logger.info(
            "Extracting text from image",
            region=region,
            game=game,
            card_quad=card_quad is not None,
            image_length=len(image) if image else 0,
        )

        return await self.post(
            "/ocr/extract",
            tenant_id=tenant_id,
            user_id=user_id,
            json_data=json_data,
        )

    async def health_check(self) -> dict[str, Any]:
        """Check OCR Service health.

        Returns:
            Health status with status, service, version, timestamp

        Raises:
            ServiceUnavailableError: Service is down
        """
        return await self.get("/health")


__all__ = ["OCRServiceClient"]

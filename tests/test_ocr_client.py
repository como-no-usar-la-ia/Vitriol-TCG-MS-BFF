"""Tests for OCR Service client."""

from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from bff_service.services.base_client import (
    BadRequestError,
    ServiceTimeoutError,
    ServiceUnavailableError,
)
from bff_service.services.ocr_client import OCRServiceClient


@pytest.fixture
def mock_response():
    """Create a mock response."""
    response = MagicMock()
    response.status_code = 200
    response.headers = {"content-type": "application/json"}
    return response


@pytest.fixture
def ocr_client() -> OCRServiceClient:
    """Create an OCR Service client."""
    return OCRServiceClient()


@pytest.fixture
def sample_image_base64():
    """Create a sample base64 image data URL."""
    return "data:image/jpeg;base64,/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0aHBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/wAALCAABAAEBAREA/8QAFAABAAAAAAAAAAAAAAAAAAAACf/EABQQAQAAAAAAAAAAAAAAAAAAAAD/2gAIAQEAAD8AVN//2Q=="


class TestOCRServiceClient:
    """Test OCR Service client."""

    # ========================================================================
    # extract_text
    # ========================================================================

    @pytest.mark.asyncio
    async def test_extract_text_success(
        self, ocr_client: OCRServiceClient, sample_image_base64: str
    ) -> None:
        """Test successful text extraction."""
        mock_response = {
            "text": "Lightning Bolt",
            "confidence": 0.95,
            "processing_time_ms": 1234.5,
            "candidates": [
                {"text": "Lightning Bolt", "confidence": 0.95}
            ],
            "region_used": "top",
            "image_dimensions": [200, 100],
        }

        with patch.object(
            ocr_client, "_request", new=AsyncMock(return_value=mock_response)
        ):
            result = await ocr_client.extract_text(
                image=sample_image_base64,
                region="top",
            )

            assert result["text"] == "Lightning Bolt"
            assert result["confidence"] == 0.95
            assert result["region_used"] == "top"

    @pytest.mark.asyncio
    async def test_extract_text_with_full_region(
        self, ocr_client: OCRServiceClient, sample_image_base64: str
    ) -> None:
        """Test text extraction with full region."""
        mock_response = {
            "text": "Lightning Bolt",
            "confidence": 0.90,
            "processing_time_ms": 1500.0,
            "candidates": [],
            "region_used": "full",
            "image_dimensions": [200, 100],
        }

        with patch.object(
            ocr_client, "_request", new=AsyncMock(return_value=mock_response)
        ) as mock_request:
            result = await ocr_client.extract_text(
                image=sample_image_base64,
                region="full",
            )

            assert result["region_used"] == "full"
            # Verify region was passed in request
            call_kwargs = mock_request.call_args.kwargs
            assert call_kwargs["json_data"]["region"] == "full"

    @pytest.mark.asyncio
    async def test_extract_text_with_tenant_context(
        self, ocr_client: OCRServiceClient, sample_image_base64: str
    ) -> None:
        """Test that tenant and user context are propagated."""
        tenant_id = uuid4()
        user_id = uuid4()

        mock_response = {
            "text": "",
            "confidence": 0.0,
            "processing_time_ms": 100.0,
            "candidates": [],
            "region_used": "top",
        }

        with patch.object(
            ocr_client, "_request", new=AsyncMock(return_value=mock_response)
        ) as mock_request:
            await ocr_client.extract_text(
                image=sample_image_base64,
                tenant_id=tenant_id,
                user_id=user_id,
            )

            call_kwargs = mock_request.call_args.kwargs
            assert call_kwargs["tenant_id"] == tenant_id
            assert call_kwargs["user_id"] == user_id

    @pytest.mark.asyncio
    async def test_extract_text_bad_request(
        self, ocr_client: OCRServiceClient
    ) -> None:
        """Test handling of bad request error."""
        with patch.object(
            ocr_client, "_request", new=AsyncMock(side_effect=BadRequestError("Invalid image", "ocr"))
        ):
            with pytest.raises(BadRequestError):
                await ocr_client.extract_text(image="invalid-data")

    @pytest.mark.asyncio
    async def test_extract_text_timeout(
        self, ocr_client: OCRServiceClient, sample_image_base64: str
    ) -> None:
        """Test handling of timeout error."""
        with patch.object(
            ocr_client, "_request", new=AsyncMock(side_effect=ServiceTimeoutError("Timeout", "ocr"))
        ):
            with pytest.raises(ServiceTimeoutError):
                await ocr_client.extract_text(image=sample_image_base64)

    @pytest.mark.asyncio
    async def test_extract_text_service_unavailable(
        self, ocr_client: OCRServiceClient, sample_image_base64: str
    ) -> None:
        """Test handling of service unavailable error."""
        with patch.object(
            ocr_client, "_request", new=AsyncMock(side_effect=ServiceUnavailableError("Service down", "ocr"))
        ):
            with pytest.raises(ServiceUnavailableError):
                await ocr_client.extract_text(image=sample_image_base64)

    # ========================================================================
    # health_check
    # ========================================================================

    @pytest.mark.asyncio
    async def test_health_check_success(self, ocr_client: OCRServiceClient) -> None:
        """Test successful health check."""
        mock_response = {
            "status": "healthy",
            "service": "ocr-service",
            "version": "0.1.0",
            "timestamp": "2024-01-01T00:00:00Z",
        }

        with patch.object(
            ocr_client, "_request", new=AsyncMock(return_value=mock_response)
        ):
            result = await ocr_client.health_check()

            assert result["status"] == "healthy"
            assert result["service"] == "ocr-service"

    @pytest.mark.asyncio
    async def test_health_check_service_unavailable(
        self, ocr_client: OCRServiceClient
    ) -> None:
        """Test health check when service is unavailable."""
        with patch.object(
            ocr_client, "_request", new=AsyncMock(side_effect=ServiceUnavailableError("Connection refused", "ocr"))
        ):
            with pytest.raises(ServiceUnavailableError):
                await ocr_client.health_check()

    # ========================================================================
    # card_quad (contorno de carta detectado on-device)
    # ========================================================================

    @pytest.mark.asyncio
    async def test_extract_text_propagates_card_quad(
        self, ocr_client: OCRServiceClient, sample_image_base64: str
    ) -> None:
        """card_quad presente: viaja en el payload hacia el OCR."""
        mock_response = {
            "text": "Lightning Bolt",
            "confidence": 0.95,
            "processing_time_ms": 100.0,
            "candidates": [],
            "region_used": "auto",
            "card_detected": True,
        }
        card_quad = [[10.0, 20.0], [300.0, 20.0], [300.0, 420.0], [10.0, 420.0]]

        with patch.object(
            ocr_client, "_request", new=AsyncMock(return_value=mock_response)
        ) as mock_request:
            result = await ocr_client.extract_text(
                image=sample_image_base64,
                region="auto",
                card_quad=card_quad,
            )

            assert result["card_detected"] is True
            call_kwargs = mock_request.call_args.kwargs
            assert call_kwargs["json_data"]["card_quad"] == card_quad

    @pytest.mark.asyncio
    async def test_extract_text_omits_card_quad_when_none(
        self, ocr_client: OCRServiceClient, sample_image_base64: str
    ) -> None:
        """Sin card_quad (cliente viejo): la key no aparece en el payload."""
        mock_response = {
            "text": "Lightning Bolt",
            "confidence": 0.95,
            "processing_time_ms": 100.0,
            "candidates": [],
            "region_used": "auto",
        }

        with patch.object(
            ocr_client, "_request", new=AsyncMock(return_value=mock_response)
        ) as mock_request:
            await ocr_client.extract_text(
                image=sample_image_base64,
                region="auto",
                card_quad=None,
            )

            call_kwargs = mock_request.call_args.kwargs
            assert "card_quad" not in call_kwargs["json_data"]

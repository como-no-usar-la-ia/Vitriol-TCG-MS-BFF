"""OCR proxy routes for BFF API Gateway.

Proxies requests to the OCR Service while propagating
tenant/user context from JWT authentication.
"""

from typing import Annotated, Literal

from fastapi import APIRouter, Body
from pydantic import BaseModel, Field

from bff_service.api.dependencies import AuthCurrentUser
from bff_service.services.ocr_client import OCRServiceClient

router = APIRouter()


# ================================================================================
# Request/Response Schemas
# ================================================================================


class OCRRequest(BaseModel):
    """Request schema for OCR text extraction."""

    image: Annotated[str, Field(..., description="Base64 encoded image (data URL format)")]
    region: Literal["top", "full", "auto"] = Field(
        "top",
        description="Region of card to focus on (top=name, full=entire card, auto=detect)",
    )


class OCRTextCandidate(BaseModel):
    """A single OCR text candidate."""

    text: str = Field(..., description="Extracted text")
    confidence: float = Field(..., ge=0.0, le=1.0, description="Confidence score (0-1)")
    bbox: list[list[float]] | None = Field(None, description="Bounding box polygon [[x1,y1], [x2,y2], [x3,y3], [x4,y4]]")


class OCRResponse(BaseModel):
    """Response schema for OCR text extraction."""

    text: str = Field(..., description="Best extracted text (card name)")
    confidence: float = Field(..., ge=0.0, le=1.0, description="Overall confidence (0-1)")
    processing_time_ms: float = Field(..., description="Processing time in milliseconds")
    candidates: list[OCRTextCandidate] = Field(
        default_factory=list,
        description="All text candidates found",
    )
    region_used: str = Field(..., description="Region that was processed")
    image_dimensions: tuple[int, int] | None = Field(
        None,
        description="Original image dimensions (width, height)",
    )


# ================================================================================
# Endpoints
# ================================================================================


@router.post(
    "/ocr/extract",
    response_model=OCRResponse,
    tags=["OCR"],
    summary="Extract text from card image",
)
async def extract_text(
    request: OCRRequest,
    user: AuthCurrentUser,
) -> dict:
    """Extract text from a card image using OCR.

    Accepts a base64-encoded image and returns the extracted text
    (typically the card name).

    This endpoint is used by the mobile app's scan feature to
    recognize card names from photos.

    Args:
        request: OCR request with image data and region option
        user: Authenticated user from JWT

    Returns:
        OCRResponse with extracted text, confidence, and candidates

    Raises:
        400: Invalid image data or format
        413: Image too large
        500: OCR processing error
        503: OCR service unavailable
    """
    client = OCRServiceClient()

    try:
        return await client.extract_text(
            image=request.image,
            region=request.region,
            tenant_id=user.tenant_id,
            user_id=user.user_id,
        )
    finally:
        await client.close()


@router.get(
    "/ocr/health",
    tags=["OCR"],
    summary="OCR service health check",
)
async def ocr_health() -> dict:
    """Check OCR Service health.

    Returns:
        Health status with status, service, version, timestamp

    Raises:
        503: OCR service unavailable
    """
    client = OCRServiceClient()

    try:
        return await client.health_check()
    finally:
        await client.close()


__all__ = ["router"]

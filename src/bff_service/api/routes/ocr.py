"""OCR proxy routes for BFF API Gateway.

Proxies requests to the OCR Service while propagating
tenant/user context from JWT authentication.
Enriches OCR results by validating set codes against the catalog.
"""

import logging
from typing import Annotated, Literal

from fastapi import APIRouter, Body
from pydantic import BaseModel, Field

from bff_service.api.dependencies import AuthCurrentUser
from bff_service.services.ocr_client import OCRServiceClient
from bff_service.services.search_client import SearchServiceClient

router = APIRouter()
logger = logging.getLogger(__name__)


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


class SetInfo(BaseModel):
    """Set information extracted from card image."""

    set_code: str | None = Field(None, description="Validated set code (None if not found in catalog)")
    collector_number: str | None = Field(None, description="Collector number")
    set_code_candidates: list[str] = Field(default_factory=list, description="All set code candidates from OCR")
    raw_text: str = Field("", description="Raw OCR text from bottom region")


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
    set_info: SetInfo | None = Field(None, description="Set information from card footer")


# ================================================================================
# Helpers
# ================================================================================


async def _validate_set_candidates(set_info: dict | None) -> dict | None:
    """Validate set_code_candidates against known catalog set codes.

    Filters OCR candidates keeping only those that exist in the catalog.
    Updates set_code to the first valid candidate.
    """
    if not set_info:
        return set_info

    candidates = set_info.get("set_code_candidates", [])
    if not candidates:
        return set_info

    try:
        search_client = SearchServiceClient()
        try:
            sets_response = await search_client.get_sets()
            known_codes = {
                s.get("set_id", "").upper()
                for s in sets_response.get("sets", [])
                if s.get("set_id")
            }
        finally:
            await search_client.close()

        if not known_codes:
            return set_info

        # Filter candidates to only valid set codes (case-insensitive)
        valid = [c for c in candidates if c.upper() in known_codes]
        logger.info(
            "Set code validation: candidates=%s, valid=%s, known_count=%d",
            candidates, valid, len(known_codes),
        )

        set_info["set_code_candidates"] = valid
        set_info["set_code"] = valid[0] if valid else None

    except Exception:
        logger.warning("Failed to validate set codes against catalog", exc_info=True)

    return set_info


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
    (typically the card name). Set code candidates are validated
    against the catalog to filter false positives.

    Args:
        request: OCR request with image data and region option
        user: Authenticated user from JWT

    Returns:
        OCRResponse with extracted text, confidence, candidates, and validated set_info

    Raises:
        400: Invalid image data or format
        413: Image too large
        500: OCR processing error
        503: OCR service unavailable
    """
    client = OCRServiceClient()

    try:
        result = await client.extract_text(
            image=request.image,
            region=request.region,
            tenant_id=user.tenant_id,
            user_id=user.user_id,
        )
    finally:
        await client.close()

    # Validate set_code candidates against catalog
    if result.get("set_info"):
        result["set_info"] = await _validate_set_candidates(result["set_info"])

    return result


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

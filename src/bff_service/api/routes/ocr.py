"""OCR proxy routes for BFF API Gateway.

Proxies requests to the OCR Service while propagating
tenant/user context from JWT authentication.
Enriches OCR results by validating set codes against the catalog.
Validates collector_number by cross-referencing with detected card name.
"""

import logging
from typing import Annotated, Literal

from fastapi import APIRouter, Body
from pydantic import BaseModel, Field
from thefuzz import fuzz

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
    game: str | None = Field(None, description="Game identifier: 'mtg', 'lairen', etc.")


class OCRTextCandidate(BaseModel):
    """A single OCR text candidate."""

    text: str = Field(..., description="Extracted text")
    confidence: float = Field(..., ge=0.0, le=1.0, description="Confidence score (0-1)")
    bbox: list[list[float]] | None = Field(None, description="Bounding box polygon [[x1,y1], [x2,y2], [x3,y3], [x4,y4]]")


class SetInfo(BaseModel):
    """Set information extracted from card image."""

    set_code: str | None = Field(None, description="Validated set code (None if not found in catalog)")
    collector_number: str | None = Field(None, description="Collector number (corrected if mismatch detected)")
    set_code_candidates: list[str] = Field(default_factory=list, description="All set code candidates from OCR")
    raw_text: str = Field("", description="Raw OCR text from bottom region")
    collector_number_corrected: bool | None = Field(None, description="True if collector_number was auto-corrected")
    original_collector_number: str | None = Field(None, description="Original collector_number before correction")
    collector_number_uncertain: bool | None = Field(None, description="True if collector_number could not be validated")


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


async def _validate_collector_number(
    card_name: str,
    set_info: dict | None,
    tenant_id: str,
    user_id: str,
) -> dict | None:
    """Validate collector_number by cross-referencing with detected card name.

    When OCR detects a card name but the collector_number might be wrong
    (common OCR errors like l→1, O→0), this function:
    1. Looks up the card by set_code + collector_number
    2. If name doesn't match, searches by name in the set
    3. Returns corrected collector_number if found

    Args:
        card_name: Card name detected by OCR
        set_info: Set info from OCR (set_code, collector_number)
        tenant_id: Tenant ID for API calls
        user_id: User ID for API calls

    Returns:
        Updated set_info with corrected collector_number, or original if no correction needed
    """
    if not set_info:
        return set_info

    set_code = set_info.get("set_code")
    collector_number = set_info.get("collector_number")

    if not set_code or not collector_number or not card_name:
        return set_info

    search_client = SearchServiceClient()
    try:
        # Step 1: Look up card by set + collector_number
        found_card = await search_client.find_by_set_and_number(
            set_code=set_code,
            collector_number=collector_number,
            tenant_id=tenant_id,
            user_id=user_id,
        )

        if found_card:
            found_name = found_card.get("name", "")
            # Check if names match (fuzzy match with 70% threshold)
            similarity = fuzz.token_sort_ratio(card_name.lower(), found_name.lower())

            if similarity >= 70:
                # Names match reasonably - collector_number is correct
                logger.info(
                    "Collector number validated: set=%s, num=%s, name='%s' vs '%s' (sim=%.0f%%)",
                    set_code, collector_number, card_name, found_name, similarity,
                )
                return set_info

            # Names don't match - collector_number is probably wrong
            logger.warning(
                "Collector number mismatch: set=%s, num=%s, detected='%s', found='%s' (sim=%.0f%%)",
                set_code, collector_number, card_name, found_name, similarity,
            )

            # Step 2: Search by name in the set to find correct collector_number
            search_result = await search_client.search(
                query=card_name,
                set_code=set_code,
                limit=5,
                tenant_id=tenant_id,
                user_id=user_id,
            )

            items = search_result.get("items", [])
            for item in items:
                item_name = item.get("name", "")
                item_similarity = fuzz.token_sort_ratio(card_name.lower(), item_name.lower())

                if item_similarity >= 80:
                    # Found a better match
                    correct_number = item.get("collector_number")
                    if correct_number and correct_number != collector_number:
                        logger.info(
                            "Corrected collector_number: set=%s, %s -> %s (name='%s')",
                            set_code, collector_number, correct_number, item_name,
                        )
                        set_info["collector_number"] = correct_number
                        set_info["collector_number_corrected"] = True
                        set_info["original_collector_number"] = collector_number
                        return set_info

            # No better match found - keep original but flag as uncertain
            logger.warning(
                "Could not find correct collector_number for '%s' in set %s",
                card_name, set_code,
            )
            set_info["collector_number_uncertain"] = True

        return set_info

    except Exception:
        logger.warning("Failed to validate collector number", exc_info=True)
        return set_info
    finally:
        await search_client.close()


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
            game=request.game,
            tenant_id=user.tenant_id,
            user_id=user.user_id,
        )
    finally:
        await client.close()

    # For Lairen TCG, skip catalog validation (Lairen set names won't match MTG catalog)
    if request.game != "lairen":
        # Validate set_code candidates against catalog
        if result.get("set_info"):
            result["set_info"] = await _validate_set_candidates(result["set_info"])

        # Validate collector_number by cross-referencing with detected card name
        if result.get("set_info") and result.get("text"):
            result["set_info"] = await _validate_collector_number(
                card_name=result["text"],
                set_info=result["set_info"],
                tenant_id=str(user.tenant_id),
                user_id=str(user.user_id),
            )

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

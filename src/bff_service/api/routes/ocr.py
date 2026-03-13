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
from bff_service.services.vector_client import VectorServiceClient

router = APIRouter()
logger = logging.getLogger(__name__)


# ================================================================================
# Request/Response Schemas
# ================================================================================


class OCRRequest(BaseModel):
    """Request schema for OCR text extraction."""

    image: Annotated[str, Field(..., max_length=20_971_520, description="Base64 encoded image (data URL format)")]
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
    detected_language: str | None = Field(
        None,
        description="Detected card language ISO code (en, es, fr, de, it, pt, ja, ko, ru)",
    )
    canonical_name: str | None = Field(
        None,
        description="Resolved English canonical name (only set for non-English cards when translations are available)",
    )


# ================================================================================
# Helpers
# ================================================================================


async def _validate_set_candidates(
    set_info: dict | None,
    tenant_id: str | None = None,
    user_id: str | None = None,
) -> dict | None:
    """Validate set_code_candidates against known catalog set codes.

    Filters OCR candidates keeping only those that exist in the catalog.
    Updates set_code to the first valid candidate.
    Also validates the set_code directly when no candidates list is present
    (removes false positives from OCR noise on Pre-Modern cards).
    """
    if not set_info:
        return set_info

    candidates = set_info.get("set_code_candidates", [])
    current_code = set_info.get("set_code")

    # Nothing to validate
    if not candidates and not current_code:
        return set_info

    try:
        search_client = SearchServiceClient()
        try:
            sets_response = await search_client.get_sets(tenant_id=tenant_id, user_id=user_id)
            known_codes = {
                s.get("set_id", "").upper()
                for s in sets_response.get("sets", [])
                if s.get("set_id")
            }
        finally:
            await search_client.close()

        if not known_codes:
            return set_info

        if candidates:
            # Filter candidates to only valid set codes (case-insensitive)
            valid = [c for c in candidates if c.upper() in known_codes]
            logger.info(
                "Set code validation: candidates=%s, valid=%s, known_count=%d",
                candidates, valid, len(known_codes),
            )
            set_info["set_code_candidates"] = valid
            set_info["set_code"] = valid[0] if valid else None
        elif current_code:
            # No candidates — validate the set_code directly.
            # OCR sometimes picks up noise from Pre-Modern card footers (e.g., "3O6")
            # that doesn't correspond to any real set.
            if current_code.upper() not in known_codes:
                logger.info(
                    "Set code validation: '%s' not in catalog, clearing (false positive)",
                    current_code,
                )
                set_info["set_code"] = None

    except Exception:
        logger.warning("Failed to validate set codes against catalog", exc_info=True)

    return set_info


async def _validate_collector_number(
    card_name: str,
    set_info: dict | None,
    tenant_id: str,
    user_id: str,
    detected_language: str | None = None,
) -> dict | None:
    """Validate collector_number by cross-referencing with detected card name.

    When OCR detects a card name but the collector_number might be wrong
    (common OCR errors like l→1, O→0), this function:
    1. Looks up the card by set_code + collector_number
    2. If name doesn't match AND language is English, searches by name in the set
    3. For non-English cards, trusts the set+number exact match (name is translated)
    4. Returns corrected collector_number if found

    Args:
        card_name: Card name detected by OCR
        set_info: Set info from OCR (set_code, collector_number)
        tenant_id: Tenant ID for API calls
        user_id: User ID for API calls
        detected_language: ISO language code detected from card text (e.g. 'es', 'fr')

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

            # Names don't match by fuzzy score.
            # For non-English cards the catalog stores English names, so a low
            # fuzzy score is expected even when set+number is correct.
            # Trust the exact set+number lookup and skip Step 2.
            if detected_language and detected_language != "en":
                logger.info(
                    "Non-English card (%s): trusting set+number match: set=%s, num=%s, "
                    "catalog_name='%s', ocr_name='%s' (sim=%.0f%%)",
                    detected_language, set_code, collector_number, found_name, card_name, similarity,
                )
                return set_info

            # English card — names don't match — collector_number is probably wrong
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


async def _semantic_fallback(
    card_name: str,
    set_info: dict | None,
) -> dict | None:
    """Attempt semantic search as fallback for Pre-Modern / name-only cards.

    Called when set_code=None (Pre-Modern cards that lack SET·EN footer format).
    Uses the Vector service to find the closest matching card by name semantics,
    returning candidates for the frontend to display.

    Args:
        card_name: Card name detected by OCR
        set_info: Set info dict to update (may be None)

    Returns:
        Updated set_info with semantic_candidates, or original on failure
    """
    if not card_name:
        return set_info

    if set_info is None:
        set_info = {"set_code": None, "collector_number": None, "set_code_candidates": [], "raw_text": ""}

    vector_client = VectorServiceClient()
    try:
        result = await vector_client.semantic_search(query=card_name, limit=5)
        items = result.get("items", [])
        if items:
            semantic_candidates = [
                {
                    "name": item.get("canonical_name", ""),
                    "set_code": item.get("set_code"),
                    "similarity": item.get("similarity"),
                }
                for item in items
            ]
            set_info["semantic_candidates"] = semantic_candidates
            logger.info(
                "Semantic fallback found %d candidates for '%s'",
                len(semantic_candidates), card_name,
            )
    except Exception:
        logger.warning("Semantic fallback failed for '%s'", card_name, exc_info=True)
    finally:
        await vector_client.close()

    return set_info


async def _resolve_canonical_name(
    card_name: str,
    lang: str,
    tenant_id: str,
    user_id: str,
) -> str | None:
    """Resolve a non-English printed card name to its English canonical name.

    Uses the Search service's /search/by-translated-name endpoint which
    queries the printed_name_{lang} columns populated by import-translations.

    Returns the canonical English name if a confident match is found,
    or None if no translation is available (columns not yet populated or
    card not found).

    Args:
        card_name: Printed card name as detected by OCR (e.g., "Dragón de Shivan")
        lang: ISO language code (es, fr, it, pt, de)
        tenant_id: Tenant ID for API calls
        user_id: User ID for API calls

    Returns:
        English canonical name (e.g., "Shivan Dragon") or None
    """
    if lang == "en" or not card_name or lang not in ("es", "fr", "it", "pt", "de"):
        return None

    search_client = SearchServiceClient()
    try:
        items = await search_client.find_by_translated_name(
            name=card_name,
            lang=lang,
            limit=5,
            tenant_id=tenant_id,
            user_id=user_id,
        )
        if not items:
            return None

        # Use thefuzz to pick the best match against the printed name
        best_score = 0
        best_canonical = None
        for item in items:
            printed = item.get(f"printed_name_{lang}", "")
            if not printed:
                continue
            score = fuzz.token_sort_ratio(card_name.lower(), printed.lower())
            if score > best_score:
                best_score = score
                best_canonical = item.get("name")

        # Require at least 60% similarity to avoid false positives
        if best_score >= 60 and best_canonical:
            logger.info(
                "Resolved canonical name: '%s' (%s) -> '%s' (score=%d%%)",
                card_name, lang, best_canonical, best_score,
            )
            return best_canonical

        # Fallback: if exact DB match was found (first item from exact query), trust it
        if items and not best_canonical:
            # Items came from exact DB match but printed_name_{lang} not in response
            # (shouldn't happen, but be safe)
            canonical = items[0].get("name")
            if canonical:
                logger.info(
                    "Resolved canonical name via exact match: '%s' (%s) -> '%s'",
                    card_name, lang, canonical,
                )
                return canonical

        return None

    except Exception:
        logger.warning(
            "Failed to resolve canonical name for '%s' (%s)", card_name, lang, exc_info=True
        )
        return None
    finally:
        await search_client.close()


async def _resolve_canonical_name_any(
    card_name: str,
    tenant_id: str,
    user_id: str,
) -> str | None:
    """Resolve a card name to its English canonical name by searching ALL languages.

    Fallback for when language detection fails — e.g., Spanish names without
    accented characters ("Tolsimir Sangrelobo") are misdetected as English.
    Only called for Pre-Modern cards (no set_code detected).

    Returns:
        English canonical name or None if not found.
    """
    if not card_name:
        return None

    search_client = SearchServiceClient()
    try:
        items = await search_client.find_by_any_translated_name(
            name=card_name,
            limit=5,
            tenant_id=tenant_id,
            user_id=user_id,
        )
        if not items:
            return None

        # Pick the item whose printed name best matches the OCR text
        best_score = 0
        best_canonical = None
        for item in items:
            for lang in ("es", "fr", "it", "pt", "de"):
                printed = item.get(f"printed_name_{lang}", "")
                if not printed:
                    continue
                score = fuzz.token_sort_ratio(card_name.lower(), printed.lower())
                if score > best_score:
                    best_score = score
                    best_canonical = item.get("name")

        if best_score >= 60 and best_canonical:
            logger.info(
                "Resolved canonical name via any-lang fallback: '%s' -> '%s' (score=%d%%)",
                card_name, best_canonical, best_score,
            )
            return best_canonical

        # Accept exact DB match even without fuzzy score
        if items and not best_canonical:
            canonical = items[0].get("name")
            if canonical:
                return canonical

        return None

    except Exception:
        logger.warning(
            "Failed any-lang canonical name resolution for '%s'", card_name, exc_info=True
        )
        return None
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

    detected_language = result.get("detected_language")

    # For Lairen TCG, skip catalog validation (Lairen set names won't match MTG catalog)
    if request.game != "lairen":
        ocr_name = result.get("text", "")

        # Phase 2: Resolve non-English printed name → English canonical name.
        # When translations are imported, this maps e.g. "Dragón de Shivan" → "Shivan Dragon"
        # so downstream fuzzy matching against the English-only catalog works correctly.
        canonical_name = ocr_name
        if detected_language and detected_language not in ("en", "ja", "ko", "ru") and ocr_name:
            resolved = await _resolve_canonical_name(
                card_name=ocr_name,
                lang=detected_language,
                tenant_id=str(user.tenant_id),
                user_id=str(user.user_id),
            )
            if resolved:
                canonical_name = resolved
                result["canonical_name"] = resolved

        # Validate set_code candidates against catalog
        if result.get("set_info"):
            result["set_info"] = await _validate_set_candidates(
                result["set_info"],
                tenant_id=str(user.tenant_id),
                user_id=str(user.user_id),
            )

        # Validate collector_number by cross-referencing with detected card name.
        # Use canonical_name (English) for fuzzy matching when available.
        if result.get("set_info") and canonical_name:
            result["set_info"] = await _validate_collector_number(
                card_name=canonical_name,
                set_info=result["set_info"],
                tenant_id=str(user.tenant_id),
                user_id=str(user.user_id),
                detected_language=detected_language,
            )

        # Phase 2b: Any-language name resolution fallback.
        # Runs when the canonical name was not resolved by Phase 2 (language-specific)
        # AND the set+number lookup didn't confirm the card (either no set_code or
        # collector_number_uncertain=True). This handles:
        #   - Pre-Modern cards with no set_code (set_code is null after validation)
        #   - Cards where OCR picked up a false set_code that passes catalog validation
        #     but fails to match the actual card (collector_number_uncertain=True)
        #   - Spanish names without accents misdetected as English (Tolsimir Sangrelobo)
        set_info = result.get("set_info") or {}
        set_lookup_unconfirmed = (
            not set_info.get("set_code")
            or set_info.get("collector_number_uncertain", False)
        )
        if canonical_name == ocr_name and ocr_name and set_lookup_unconfirmed:
            resolved = await _resolve_canonical_name_any(
                card_name=ocr_name,
                tenant_id=str(user.tenant_id),
                user_id=str(user.user_id),
            )
            if resolved:
                canonical_name = resolved
                result["canonical_name"] = resolved

        # Semantic fallback for Pre-Modern cards (no set code in footer).
        # Use canonical_name if we resolved it, otherwise use OCR text.
        set_info = result.get("set_info") or {}
        if canonical_name and not set_info.get("set_code"):
            result["set_info"] = await _semantic_fallback(
                card_name=canonical_name,
                set_info=result.get("set_info"),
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

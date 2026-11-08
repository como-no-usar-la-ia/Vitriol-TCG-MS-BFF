"""OCR proxy routes para BFF API Gateway.

Proxea requests al OCR Service propagando contexto tenant/user desde JWT.
Enriquece resultados OCR validando set codes contra el catálogo.
Valida collector_number cruzando con el nombre de carta detectado.
"""

import asyncio
import logging
import time
import unicodedata
from typing import Annotated, Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field
from thefuzz import fuzz

from bff_service.api.dependencies import AuthCurrentUser
from bff_service.services.ocr_client import OCRServiceClient
from bff_service.services.search_client import SearchServiceClient
from bff_service.services.vector_client import VectorServiceClient

router = APIRouter()
logger = logging.getLogger(__name__)

# Caché in-memory de set codes conocidos (TTL 5 minutos)
_SETS_CACHE_TTL = 300  # 5 minutos en segundos
_sets_cache: set[str] | None = None
_sets_cache_timestamp: float = 0.0


async def _get_known_set_codes(
    search_client: SearchServiceClient,
    tenant_id: str | None = None,
    user_id: str | None = None,
) -> set[str]:
    """Obtener set codes conocidos, con caché in-memory de 5 minutos."""
    global _sets_cache, _sets_cache_timestamp

    now = time.monotonic()
    if _sets_cache is not None and (now - _sets_cache_timestamp) < _SETS_CACHE_TTL:
        return _sets_cache

    sets_response = await search_client.get_sets(tenant_id=tenant_id, user_id=user_id)
    known_codes = {
        s.get("set_id", "").upper()
        for s in sets_response.get("sets", [])
        if s.get("set_id")
    }

    if known_codes:
        _sets_cache = known_codes
        _sets_cache_timestamp = now
        logger.info("Sets cache refreshed: %d codes", len(known_codes))

    return known_codes


# ================================================================================
# Request/Response Schemas
# ================================================================================


class OCRRequest(BaseModel):
    """Request schema for OCR text extraction."""

    image: Annotated[str, Field(..., max_length=20_971_520, description="Base64 encoded image (data URL format)")]
    region: Literal["top", "full", "auto"] = Field(
        "auto",
        description="Region of card to focus on (top=name, full=entire card, auto=detect)",
    )
    game: str | None = Field(None, description="Game identifier: 'mtg', 'lairen', etc.")
    card_quad: list[list[float]] | None = Field(
        None,
        description="Contorno de la carta detectado on-device: 4 puntos [x, y] en píxeles de la imagen enviada",
    )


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
    card_detected: bool | None = Field(
        None,
        description="True si la carta fue localizada y recortada por el OCR (quad del cliente o detección propia)",
    )


# ================================================================================
# Helpers
# ================================================================================


async def _validate_set_candidates(
    set_info: dict | None,
    search_client: SearchServiceClient,
    tenant_id: str | None = None,
    user_id: str | None = None,
) -> dict | None:
    """Validar set_code_candidates contra set codes conocidos del catálogo.

    Usa caché in-memory de 5 minutos para evitar llamar a Search en cada request.
    """
    if not set_info:
        return set_info

    candidates = set_info.get("set_code_candidates", [])
    current_code = set_info.get("set_code")

    if not candidates and not current_code:
        return set_info

    try:
        known_codes = await _get_known_set_codes(search_client, tenant_id, user_id)

        if not known_codes:
            return set_info

        if candidates:
            valid = [c for c in candidates if c.upper() in known_codes]
            logger.info(
                "Set code validation: candidates=%s, valid=%s, known_count=%d",
                candidates, valid, len(known_codes),
            )
            set_info["set_code_candidates"] = valid
            set_info["set_code"] = valid[0] if valid else None
        elif current_code and current_code.upper() not in known_codes:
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
    search_client: SearchServiceClient,
    tenant_id: str,
    user_id: str,
    detected_language: str | None = None,
) -> dict | None:
    """Validar collector_number cruzando con el nombre de carta detectado.

    Guard clauses para aplanar nesting.
    """
    if not set_info:
        return set_info

    set_code = set_info.get("set_code")
    collector_number = set_info.get("collector_number")

    if not set_code or not collector_number or not card_name:
        return set_info

    try:
        found_card = await search_client.find_by_set_and_number(
            set_code=set_code,
            collector_number=collector_number,
            tenant_id=tenant_id,
            user_id=user_id,
        )

        if not found_card:
            return set_info

        found_name = found_card.get("name", "")
        similarity = fuzz.token_sort_ratio(card_name.lower(), found_name.lower())

        # Nombres coinciden — collector_number correcto
        if similarity >= 70:
            logger.info(
                "Collector number validated: set=%s, num=%s, name='%s' vs '%s' (sim=%.0f%%)",
                set_code, collector_number, card_name, found_name, similarity,
            )
            return set_info

        # Carta no-inglés: confiar en set+number (catálogo tiene nombres ingleses)
        if detected_language and detected_language != "en":
            logger.info(
                "Non-English card (%s): trusting set+number match: set=%s, num=%s, "
                "catalog_name='%s', ocr_name='%s' (sim=%.0f%%)",
                detected_language, set_code, collector_number, found_name, card_name, similarity,
            )
            return set_info

        # Carta inglés — nombres no coinciden — buscar el número correcto
        logger.warning(
            "Collector number mismatch: set=%s, num=%s, detected='%s', found='%s' (sim=%.0f%%)",
            set_code, collector_number, card_name, found_name, similarity,
        )

        search_result = await search_client.search(
            query=card_name,
            set_code=set_code,
            limit=5,
            tenant_id=tenant_id,
            user_id=user_id,
        )

        for item in search_result.get("items", []):
            item_name = item.get("name", "")
            item_similarity = fuzz.token_sort_ratio(card_name.lower(), item_name.lower())
            if item_similarity < 80:
                continue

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

        logger.warning(
            "Could not find correct collector_number for '%s' in set %s",
            card_name, set_code,
        )
        set_info["collector_number_uncertain"] = True

    except Exception:
        logger.warning("Failed to validate collector number", exc_info=True)

    return set_info


async def _semantic_fallback(
    card_name: str,
    set_info: dict | None,
) -> dict | None:
    """Semantic search como fallback para cartas Pre-Modern / sin set code."""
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


def _strip_accents(text: str) -> str:
    """Elimina diacríticos (acentos) de un texto normalizando a NFD y descartando Mn.

    Convierte 'Canción' → 'Cancion', 'Dragón' → 'Dragon', 'Mecaraña' → 'Mecarana'.
    Permite comparar texto con y sin acentos de forma consistente.
    """
    return "".join(
        c for c in unicodedata.normalize("NFD", text)
        if unicodedata.category(c) != "Mn"
    )


def _best_fuzzy_match(
    query: str,
    items: list[dict],
    name_key: str,
    threshold: int = 60,
) -> tuple[str | None, int]:
    """Buscar el mejor fuzzy match en una lista de items.

    Normaliza acentos antes de comparar para que 'cancion' haga match perfecto
    con 'Canción'. Retorna (nombre_canónico, score) o (None, 0) si ninguno
    supera threshold.
    """
    best_score = 0
    best_canonical = None
    query_normalized = _strip_accents(query.lower())
    for item in items:
        printed = item.get(name_key, "")
        if not printed:
            continue
        score = fuzz.token_sort_ratio(query_normalized, _strip_accents(printed.lower()))
        if score > best_score:
            best_score = score
            best_canonical = item.get("name")

    if best_score >= threshold and best_canonical:
        return best_canonical, best_score
    return None, best_score


async def _resolve_english_name_fuzzy(
    ocr_name: str,
    search_client: SearchServiceClient,
    tenant_id: str,
    user_id: str,
    threshold: int = 75,
) -> str | None:
    """Validar y corregir nombre en inglés via fuzzy search en catálogo.

    Para cartas en inglés, Tesseract puede producir ruido (tokens de maná,
    sustituciones de caracteres). Esta función busca el nombre más cercano
    en el catálogo y lo retorna si supera el umbral de similitud.

    Retorna el nombre canónico corregido, o None si ningún match supera threshold.
    """
    try:
        search_result = await search_client.search(
            query=ocr_name,
            limit=5,
            tenant_id=tenant_id,
            user_id=user_id,
        )
        items = search_result.get("items", [])
        if not items:
            return None

        best_name, score = _best_fuzzy_match(ocr_name, items, "name", threshold)
        if best_name:
            logger.info(
                "Corrección fuzzy inglés: '%s' -> '%s' (score=%d%%)",
                ocr_name, best_name, score,
            )
        return best_name
    except Exception:
        logger.warning(
            "Fuzzy fallback inglés falló para '%s'", ocr_name, exc_info=True,
        )
        return None


async def _resolve_canonical_name(
    card_name: str,
    lang: str,
    search_client: SearchServiceClient,
    tenant_id: str,
    user_id: str,
) -> str | None:
    """Resolver nombre impreso no-inglés → nombre canónico inglés."""
    if lang == "en" or not card_name or lang not in ("es", "fr", "it", "pt", "de"):
        return None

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

        canonical, score = _best_fuzzy_match(card_name, items, f"printed_name_{lang}")
        if canonical:
            logger.info(
                "Resolved canonical name: '%s' (%s) -> '%s' (score=%d%%)",
                card_name, lang, canonical, score,
            )
            return canonical

        # Fallback: DB match exacto sin printed_name
        first_canonical = items[0].get("name")
        if first_canonical:
            logger.info(
                "Resolved canonical name via exact match: '%s' (%s) -> '%s'",
                card_name, lang, first_canonical,
            )
            return first_canonical

        return None

    except Exception:
        logger.warning(
            "Failed to resolve canonical name for '%s' (%s)", card_name, lang, exc_info=True
        )
        return None


async def _resolve_canonical_name_any(
    card_name: str,
    search_client: SearchServiceClient,
    tenant_id: str,
    user_id: str,
) -> tuple[str | None, str | None]:
    """Resolver nombre de carta buscando en TODOS los idiomas.

    Retorna (nombre_canónico, idioma_detectado). El idioma es el de la columna
    translated que hizo mejor match; "en" si fue un match exacto en inglés;
    None si no se pudo resolver.
    """
    if not card_name:
        return None, None

    try:
        items = await search_client.find_by_any_translated_name(
            name=card_name,
            limit=5,
            tenant_id=tenant_id,
            user_id=user_id,
        )
        if not items:
            return None, None

        # Buscar en todos los idiomas no-inglés (traducidos).
        # Se usan dos umbrales distintos:
        #   ≥80%: resolución + idioma confirmado
        #   ≥60%: resolución sin idioma (el nombre inglés es correcto pero no sabemos el idioma)
        # Se ignora la columna si el nombre traducido es idéntico al nombre inglés
        # (ej: guild names de Ravnica que son iguales en todas las lenguas → falso positivo).
        _LANG_CONFIRM_THRESHOLD = 80
        best_score = 0
        best_canonical = None
        best_lang = None
        card_name_normalized = _strip_accents(card_name.lower())
        for item in items:
            english_name = item.get("name", "")

            # Inglés primero: si el OCR leyó el nombre en inglés, debe ganar
            if english_name:
                score = fuzz.token_sort_ratio(card_name_normalized, _strip_accents(english_name.lower()))
                if score > best_score:
                    best_score = score
                    best_canonical = english_name
                    best_lang = "en"

            for lang in ("es", "fr", "it", "pt", "de"):
                printed = item.get(f"printed_name_{lang}", "")
                if not printed:
                    continue
                # Ignorar si el nombre traducido es idéntico al nombre inglés:
                # ej. guild names de Ravnica tienen printed_name_pt = "Simic Cluestone"
                if printed.lower() == english_name.lower():
                    continue
                score = fuzz.token_sort_ratio(card_name_normalized, _strip_accents(printed.lower()))
                if score > best_score:
                    best_score = score
                    best_canonical = english_name
                    best_lang = lang

        if best_score >= 60 and best_canonical:
            # Solo asignamos idioma si el match es suficientemente confiable
            resolved_lang = best_lang if best_score >= _LANG_CONFIRM_THRESHOLD else "en"
            logger.info(
                "Resolved canonical name via any-lang: '%s' -> '%s' (%s, score=%d%%)",
                card_name, best_canonical, resolved_lang, best_score,
            )
            return best_canonical, resolved_lang

        # Ninguna columna traducida hizo match: el nombre es inglés
        if items:
            canonical = items[0].get("name")
            if canonical:
                return canonical, "en"

        return None, None

    except Exception:
        logger.warning(
            "Failed any-lang canonical name resolution for '%s'", card_name, exc_info=True
        )
        return None, None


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
    """Extraer texto de una imagen de carta usando OCR.

    Acepta imagen base64 y retorna texto extraído (nombre de carta).
    Los set code candidates se validan contra el catálogo.
    """
    client = OCRServiceClient()

    try:
        result = await client.extract_text(
            image=request.image,
            region=request.region,
            game=request.game,
            card_quad=request.card_quad,
            tenant_id=user.tenant_id,
            user_id=user.user_id,
        )
    finally:
        await client.close()

    detected_language = result.get("detected_language")

    # Para Lairen TCG, saltar validación de catálogo
    if request.game == "lairen":
        return result

    ocr_name = result.get("text", "")
    tenant_id = str(user.tenant_id)
    user_id = str(user.user_id)

    # Un solo SearchServiceClient para toda la pipeline
    search_client = SearchServiceClient()
    try:
        canonical_name = ocr_name
        has_set_info = bool(result.get("set_info"))

        # Fase 2: resolución de nombre canónico según idioma detectado.
        # detected_language == None → sin footer ni señal Unicode → idioma desconocido.
        # En ese caso se usa búsqueda multi-idioma directamente (Fase 2b) en vez de
        # asumir inglés, para evitar falsos positivos que bloqueen el fallback correcto.
        needs_canonical = (
            detected_language
            and detected_language not in ("en", "ja", "ko", "ru")
            and ocr_name
        )

        if needs_canonical and has_set_info:
            resolved, validated_set_info = await asyncio.gather(
                _resolve_canonical_name(
                    card_name=ocr_name, lang=detected_language,
                    search_client=search_client,
                    tenant_id=tenant_id, user_id=user_id,
                ),
                _validate_set_candidates(
                    result["set_info"], search_client=search_client,
                    tenant_id=tenant_id, user_id=user_id,
                ),
            )
            if resolved:
                canonical_name = resolved
                result["canonical_name"] = resolved
            result["set_info"] = validated_set_info
        elif needs_canonical:
            resolved = await _resolve_canonical_name(
                card_name=ocr_name, lang=detected_language,
                search_client=search_client,
                tenant_id=tenant_id, user_id=user_id,
            )
            if resolved:
                canonical_name = resolved
                result["canonical_name"] = resolved
        elif has_set_info:
            result["set_info"] = await _validate_set_candidates(
                result["set_info"], search_client=search_client,
                tenant_id=tenant_id, user_id=user_id,
            )

        # Fase 2b: búsqueda multi-idioma.
        # Corre cuando: (a) idioma desconocido (None), o (b) nombre sin resolver
        # y set sin confirmar (fallback clásico para cualquier idioma).
        set_info = result.get("set_info") or {}
        set_lookup_unconfirmed = (
            not set_info.get("set_code")
            or set_info.get("collector_number_uncertain", False)
        )
        run_any_lang = (
            detected_language is None  # sin footer ni Unicode → no sabemos el idioma
            or (canonical_name == ocr_name and ocr_name and set_lookup_unconfirmed)
        )
        if run_any_lang and ocr_name and canonical_name == ocr_name:
            resolved, resolved_lang = await _resolve_canonical_name_any(
                card_name=ocr_name, search_client=search_client,
                tenant_id=tenant_id, user_id=user_id,
            )
            if resolved:
                canonical_name = resolved
                result["canonical_name"] = resolved
                # Actualizar el idioma detectado con el idioma real del match
                if resolved_lang:
                    detected_language = resolved_lang
                    result["detected_language"] = resolved_lang

        # Fase 2c: fuzzy en inglés para corregir errores OCR en cartas inglesas.
        # Solo corre si el idioma es inglés (confirmado por footer o resuelto) y
        # el nombre aún no fue corregido.
        if detected_language == "en" and ocr_name and canonical_name == ocr_name:
            corrected = await _resolve_english_name_fuzzy(
                ocr_name=ocr_name,
                search_client=search_client,
                tenant_id=tenant_id,
                user_id=user_id,
            )
            if corrected:
                canonical_name = corrected
                result["text"] = corrected
                result["canonical_name"] = corrected

        # Fase 4: Validar collector_number (depende de fases 2+3)
        if result.get("set_info") and canonical_name:
            result["set_info"] = await _validate_collector_number(
                card_name=canonical_name,
                set_info=result["set_info"],
                search_client=search_client,
                tenant_id=tenant_id, user_id=user_id,
                detected_language=detected_language,
            )

        # Fase 4b: semantic fallback para cartas Pre-Modern
        set_info = result.get("set_info") or {}
        if canonical_name and not set_info.get("set_code"):
            result["set_info"] = await _semantic_fallback(
                card_name=canonical_name,
                set_info=result.get("set_info"),
            )
    finally:
        await search_client.close()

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

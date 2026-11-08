"""Tests for OCR proxy routes."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import bff_service.api.routes.ocr as ocr_module
from bff_service.api.dependencies import CurrentUser, get_current_user
from bff_service.api.routes.ocr import router as ocr_router

# ================================================================================
# Fixtures
# ================================================================================


@pytest.fixture
def app_with_auth(mock_user: CurrentUser) -> FastAPI:
    """Create test app with OCR routes and auth."""

    app = FastAPI()

    # Mock auth dependency
    async def mock_get_current_user():
        return mock_user

    app.dependency_overrides[get_current_user] = mock_get_current_user
    app.include_router(ocr_router, prefix="/api/v1")

    return app


@pytest.fixture
def sample_image_base64():
    """Create a sample base64 image data URL."""
    return "data:image/jpeg;base64,/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0aHBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/wAALCAABAAEBAREA/8QAFAABAAAAAAAAAAAAAAAAAAAACf/EABQQAQAAAAAAAAAAAAAAAAAAAAD/2gAIAQEAAD8AVN//2Q=="


@pytest.fixture(autouse=True)
def _reset_sets_cache():
    """Resetear caché de set codes entre tests."""
    ocr_module._sets_cache = None
    ocr_module._sets_cache_timestamp = 0.0
    yield
    ocr_module._sets_cache = None
    ocr_module._sets_cache_timestamp = 0.0


# ================================================================================
# POST /ocr/extract Endpoint Tests
# ================================================================================


class TestOCRExtractEndpoint:
    """Tests for POST /api/v1/ocr/extract endpoint."""

    @pytest.mark.asyncio
    async def test_extract_success(
        self, app_with_auth: FastAPI, sample_image_base64: str
    ) -> None:
        """Test successful text extraction."""

        mock_response = {
            "text": "Lightning Bolt",
            "confidence": 0.95,
            "processing_time_ms": 1234.5,
            "candidates": [
                {"text": "Lightning Bolt", "confidence": 0.95, "bbox": None}
            ],
            "region_used": "top",
            "image_dimensions": [200, 100],
        }

        with patch("bff_service.api.routes.ocr.OCRServiceClient") as MockClient:
            mock_client = MagicMock()
            mock_client.extract_text = AsyncMock(return_value=mock_response)
            mock_client.close = AsyncMock()
            MockClient.return_value = mock_client

            client = TestClient(app_with_auth)
            response = client.post(
                "/api/v1/ocr/extract",
                json={"image": sample_image_base64, "region": "top"},
            )

            assert response.status_code == 200
            data = response.json()
            assert data["text"] == "Lightning Bolt"
            assert data["confidence"] == 0.95
            assert data["region_used"] == "top"

    @pytest.mark.asyncio
    async def test_extract_with_default_region(
        self, app_with_auth: FastAPI, sample_image_base64: str
    ) -> None:
        """Test extraction with default region."""

        mock_response = {
            "text": "Test",
            "confidence": 0.8,
            "processing_time_ms": 500.0,
            "candidates": [],
            "region_used": "top",
        }

        with patch("bff_service.api.routes.ocr.OCRServiceClient") as MockClient:
            mock_client = MagicMock()
            mock_client.extract_text = AsyncMock(return_value=mock_response)
            mock_client.close = AsyncMock()
            MockClient.return_value = mock_client

            client = TestClient(app_with_auth)
            response = client.post(
                "/api/v1/ocr/extract",
                json={"image": sample_image_base64},  # No region specified
            )

            assert response.status_code == 200
            # Verify default region "auto" was used (activa la detección
            # de carta server-side; "top" la desactivaba)
            mock_client.extract_text.assert_called_once()
            call_kwargs = mock_client.extract_text.call_args.kwargs
            assert call_kwargs["region"] == "auto"

    @pytest.mark.asyncio
    async def test_extract_with_full_region(
        self, app_with_auth: FastAPI, sample_image_base64: str
    ) -> None:
        """Test extraction with full region."""

        mock_response = {
            "text": "Full Text",
            "confidence": 0.85,
            "processing_time_ms": 800.0,
            "candidates": [],
            "region_used": "full",
        }

        with patch("bff_service.api.routes.ocr.OCRServiceClient") as MockClient:
            mock_client = MagicMock()
            mock_client.extract_text = AsyncMock(return_value=mock_response)
            mock_client.close = AsyncMock()
            MockClient.return_value = mock_client

            client = TestClient(app_with_auth)
            response = client.post(
                "/api/v1/ocr/extract",
                json={"image": sample_image_base64, "region": "full"},
            )

            assert response.status_code == 200
            data = response.json()
            assert data["region_used"] == "full"

    @pytest.mark.asyncio
    async def test_extract_requires_authentication(
        self, sample_image_base64: str
    ) -> None:
        """Test that authentication is required."""
        # Create app without auth override
        app = FastAPI()
        app.include_router(ocr_router, prefix="/api/v1")

        client = TestClient(app)
        response = client.post(
            "/api/v1/ocr/extract",
            json={"image": sample_image_base64},
        )

        # Should fail without auth (422 because mock_user dependency fails)
        assert response.status_code in [401, 403, 422]

    @pytest.mark.asyncio
    async def test_extract_requires_image(self, app_with_auth: FastAPI) -> None:
        """Test that image is required."""
        client = TestClient(app_with_auth)
        response = client.post(
            "/api/v1/ocr/extract",
            json={},  # No image
        )

        assert response.status_code == 422  # Validation error

    @pytest.mark.asyncio
    async def test_extract_invalid_region(
        self, app_with_auth: FastAPI, sample_image_base64: str
    ) -> None:
        """Test that invalid region is rejected."""
        client = TestClient(app_with_auth)
        response = client.post(
            "/api/v1/ocr/extract",
            json={"image": sample_image_base64, "region": "invalid"},
        )

        assert response.status_code == 422  # Validation error


# ================================================================================
# Set Code Validation Tests
# ================================================================================


class TestSetCodeValidation:
    """Tests for set_code_candidates validation against catalog."""

    @pytest.mark.asyncio
    async def test_extract_validates_set_code_against_catalog(
        self, app_with_auth: FastAPI, sample_image_base64: str
    ) -> None:
        """Test that set_code_candidates are validated against known sets."""
        mock_ocr_response = {
            "text": "Path to Exile",
            "confidence": 0.92,
            "processing_time_ms": 1500.0,
            "candidates": [{"text": "Path to Exile", "confidence": 0.92, "bbox": None}],
            "region_used": "auto",
            "image_dimensions": [756, 1058],
            "set_info": {
                "set_code": "SS2",
                "collector_number": "4",
                "set_code_candidates": ["SS2", "EN", "DAARKEN"],
                "raw_text": "SS2ENDAARKEN",
            },
        }

        mock_sets_response = {
            "sets": [
                {"set_id": "SS2", "card_count": 8},
                {"set_id": "ONE", "card_count": 400},
                {"set_id": "DMU", "card_count": 350},
            ]
        }

        with (
            patch("bff_service.api.routes.ocr.OCRServiceClient") as MockOCR,
            patch("bff_service.api.routes.ocr.SearchServiceClient") as MockSearch,
        ):
            mock_ocr = MagicMock()
            mock_ocr.extract_text = AsyncMock(return_value=mock_ocr_response)
            mock_ocr.close = AsyncMock()
            MockOCR.return_value = mock_ocr

            mock_search = MagicMock()
            mock_search.get_sets = AsyncMock(return_value=mock_sets_response)
            mock_search.close = AsyncMock()
            MockSearch.return_value = mock_search

            client = TestClient(app_with_auth)
            response = client.post(
                "/api/v1/ocr/extract",
                json={"image": sample_image_base64, "region": "auto"},
            )

            assert response.status_code == 200
            data = response.json()
            set_info = data["set_info"]
            # SS2 is valid, EN and DAARKEN are not
            assert set_info["set_code"] == "SS2"
            assert set_info["set_code_candidates"] == ["SS2"]

    @pytest.mark.asyncio
    async def test_extract_no_valid_set_code(
        self, app_with_auth: FastAPI, sample_image_base64: str
    ) -> None:
        """Test that set_code becomes None when no candidates match catalog."""
        mock_ocr_response = {
            "text": "Some Card",
            "confidence": 0.90,
            "processing_time_ms": 1000.0,
            "candidates": [],
            "region_used": "auto",
            "set_info": {
                "set_code": "XYZ",
                "collector_number": "42",
                "set_code_candidates": ["XYZ", "ABC"],
                "raw_text": "XYZ 42",
            },
        }

        mock_sets_response = {
            "sets": [{"set_id": "ONE", "card_count": 400}]
        }

        with (
            patch("bff_service.api.routes.ocr.OCRServiceClient") as MockOCR,
            patch("bff_service.api.routes.ocr.SearchServiceClient") as MockSearch,
        ):
            mock_ocr = MagicMock()
            mock_ocr.extract_text = AsyncMock(return_value=mock_ocr_response)
            mock_ocr.close = AsyncMock()
            MockOCR.return_value = mock_ocr

            mock_search = MagicMock()
            mock_search.get_sets = AsyncMock(return_value=mock_sets_response)
            mock_search.close = AsyncMock()
            MockSearch.return_value = mock_search

            client = TestClient(app_with_auth)
            response = client.post(
                "/api/v1/ocr/extract",
                json={"image": sample_image_base64, "region": "auto"},
            )

            assert response.status_code == 200
            data = response.json()
            assert data["set_info"]["set_code"] is None
            assert data["set_info"]["set_code_candidates"] == []

    @pytest.mark.asyncio
    async def test_set_code_false_positive_without_candidates(
        self, app_with_auth: FastAPI, sample_image_base64: str
    ) -> None:
        """Test that a set_code OCR false positive is cleared when no candidates list.

        Pre-Modern cards (e.g., Ravnica 2005) have no set_code in the footer.
        OCR sometimes picks up noise as a set_code (e.g., "3O6") without a
        candidates list. The validator must clear these false positives so that
        Phase 2b (any-language fallback) can activate.
        """
        mock_ocr_response = {
            "text": "Tolsimir Sangrelobo",
            "confidence": 0.90,
            "processing_time_ms": 1000.0,
            "candidates": [],
            "region_used": "auto",
            "detected_language": "en",
            "set_info": {
                "set_code": "3O6",       # OCR noise — not a real set
                "collector_number": "236",
                "set_code_candidates": [],  # No candidates list
                "raw_text": "3O6 236",
            },
        }

        mock_sets_response = {
            "sets": [{"set_id": "RAV", "card_count": 306}, {"set_id": "ONE", "card_count": 400}]
        }

        mock_any_translated = [
            {
                "id": "__REDACTADO_TOKEN__",
                "name": "Tolsimir Wolfblood",
                "printed_name_es": "Tolsimir Sangrelobo",
            }
        ]

        with (
            patch("bff_service.api.routes.ocr.OCRServiceClient") as MockOCR,
            patch("bff_service.api.routes.ocr.SearchServiceClient") as MockSearch,
            patch("bff_service.api.routes.ocr.VectorServiceClient") as MockVector,
        ):
            mock_ocr = MagicMock()
            mock_ocr.extract_text = AsyncMock(return_value=mock_ocr_response)
            mock_ocr.close = AsyncMock()
            MockOCR.return_value = mock_ocr

            mock_search = MagicMock()
            mock_search.get_sets = AsyncMock(return_value=mock_sets_response)
            mock_search.find_by_any_translated_name = AsyncMock(return_value=mock_any_translated)
            mock_search.close = AsyncMock()
            MockSearch.return_value = mock_search

            mock_vector = MagicMock()
            mock_vector.semantic_search = AsyncMock(return_value={"items": []})
            mock_vector.close = AsyncMock()
            MockVector.return_value = mock_vector

            client = TestClient(app_with_auth)
            response = client.post(
                "/api/v1/ocr/extract",
                json={"image": sample_image_base64, "region": "auto"},
            )

            assert response.status_code == 200
            data = response.json()
            # The false positive set_code "3O6" should have been cleared
            assert data["set_info"]["set_code"] is None
            # Phase 2b should have resolved the canonical name
            assert data.get("canonical_name") == "Tolsimir Wolfblood"

    @pytest.mark.asyncio
    async def test_extract_search_service_failure_graceful(
        self, app_with_auth: FastAPI, sample_image_base64: str
    ) -> None:
        """Test graceful fallback when Search Service is unavailable."""
        mock_ocr_response = {
            "text": "Card Name",
            "confidence": 0.90,
            "processing_time_ms": 1000.0,
            "candidates": [],
            "region_used": "auto",
            "set_info": {
                "set_code": "ONE",
                "collector_number": "42",
                "set_code_candidates": ["ONE"],
                "raw_text": "ONE 42",
            },
        }

        with (
            patch("bff_service.api.routes.ocr.OCRServiceClient") as MockOCR,
            patch("bff_service.api.routes.ocr.SearchServiceClient") as MockSearch,
        ):
            mock_ocr = MagicMock()
            mock_ocr.extract_text = AsyncMock(return_value=mock_ocr_response)
            mock_ocr.close = AsyncMock()
            MockOCR.return_value = mock_ocr

            mock_search = MagicMock()
            mock_search.get_sets = AsyncMock(side_effect=Exception("Connection refused"))
            mock_search.close = AsyncMock()
            MockSearch.return_value = mock_search

            client = TestClient(app_with_auth)
            response = client.post(
                "/api/v1/ocr/extract",
                json={"image": sample_image_base64, "region": "auto"},
            )

            # Should still return 200 with original set_info (not validated)
            assert response.status_code == 200
            data = response.json()
            assert data["set_info"]["set_code"] == "ONE"

    @pytest.mark.asyncio
    async def test_extract_no_set_info_skips_validation(
        self, app_with_auth: FastAPI, sample_image_base64: str
    ) -> None:
        """Test that responses without set_info skip validation."""
        mock_ocr_response = {
            "text": "Lightning Bolt",
            "confidence": 0.95,
            "processing_time_ms": 800.0,
            "candidates": [],
            "region_used": "top",
        }

        with patch("bff_service.api.routes.ocr.OCRServiceClient") as MockOCR:
            mock_ocr = MagicMock()
            mock_ocr.extract_text = AsyncMock(return_value=mock_ocr_response)
            mock_ocr.close = AsyncMock()
            MockOCR.return_value = mock_ocr

            client = TestClient(app_with_auth)
            response = client.post(
                "/api/v1/ocr/extract",
                json={"image": sample_image_base64, "region": "top"},
            )

            assert response.status_code == 200


# ================================================================================
# GET /ocr/health Endpoint Tests
# ================================================================================


class TestOCRHealthEndpoint:
    """Tests for GET /api/v1/ocr/health endpoint."""

    def test_health_success(self) -> None:
        """Test successful health check."""

        mock_response = {
            "status": "healthy",
            "service": "ocr-service",
            "version": "0.1.0",
            "timestamp": "2024-01-01T00:00:00Z",
        }

        with patch("bff_service.api.routes.ocr.OCRServiceClient") as MockClient:
            mock_client = MagicMock()
            mock_client.health_check = AsyncMock(return_value=mock_response)
            mock_client.close = AsyncMock()
            MockClient.return_value = mock_client

            app = FastAPI()
            app.include_router(ocr_router, prefix="/api/v1")
            client = TestClient(app)

            response = client.get("/api/v1/ocr/health")

            assert response.status_code == 200
            data = response.json()
            assert data["status"] == "healthy"
            assert data["service"] == "ocr-service"


# ================================================================================
# Collector Number Validation — Non-English Cards
# ================================================================================


class TestCollectorNumberNonEnglish:
    """Tests for collector number validation logic with non-English cards."""

    @pytest.mark.asyncio
    async def test_non_english_card_trusts_set_and_number(
        self, app_with_auth: FastAPI, sample_image_base64: str
    ) -> None:
        """Non-English card: set+number exact match must NOT mark collector_number_uncertain.

        Scenario: Spanish card 'Dragón de Shivan' — OCR detects set_code=7ED,
        collector_number=181. The catalog has 'Shivan Dragon' (English). Fuzzy
        score between 'dragón de shivan' and 'shivan dragon' is ~30% (below 70%),
        but because detected_language='es' we should trust the exact set+number lookup
        and return the result WITHOUT collector_number_uncertain=True.
        """
        mock_ocr_response = {
            "text": "Dragón de Shivan",
            "confidence": 0.91,
            "processing_time_ms": 1800.0,
            "candidates": [{"text": "Dragón de Shivan", "confidence": 0.91, "bbox": None}],
            "region_used": "auto",
            "image_dimensions": [756, 1058],
            "detected_language": "es",
            "set_info": {
                "set_code": "7ED",
                "collector_number": "181",
                "set_code_candidates": ["7ED"],
                "raw_text": "7ED·EN 181",
            },
        }

        # Catalog has English name for this set+number
        mock_found_card = {"name": "Shivan Dragon", "collector_number": "181"}

        mock_sets_response = {
            "sets": [{"set_id": "7ED", "card_count": 350}]
        }

        with (
            patch("bff_service.api.routes.ocr.OCRServiceClient") as MockOCR,
            patch("bff_service.api.routes.ocr.SearchServiceClient") as MockSearch,
        ):
            mock_ocr = MagicMock()
            mock_ocr.extract_text = AsyncMock(return_value=mock_ocr_response)
            mock_ocr.close = AsyncMock()
            MockOCR.return_value = mock_ocr

            mock_search = MagicMock()
            mock_search.get_sets = AsyncMock(return_value=mock_sets_response)
            mock_search.find_by_set_and_number = AsyncMock(return_value=mock_found_card)
            mock_search.close = AsyncMock()
            MockSearch.return_value = mock_search

            client = TestClient(app_with_auth)
            response = client.post(
                "/api/v1/ocr/extract",
                json={"image": sample_image_base64, "region": "auto"},
            )

            assert response.status_code == 200
            data = response.json()
            assert data["detected_language"] == "es"
            set_info = data["set_info"]
            # Must NOT be marked uncertain — set+number was found and language is non-English
            assert set_info.get("collector_number_uncertain") is not True
            assert set_info["collector_number"] == "181"

    @pytest.mark.asyncio
    async def test_english_card_mismatch_marks_uncertain(
        self, app_with_auth: FastAPI, sample_image_base64: str
    ) -> None:
        """English card with set+number mismatch IS still marked uncertain.

        OCR reads 'Shivan Dragon' but set+number points to 'Serra Angel'. Because
        the language is English and names diverge >30%, Step B runs and fails,
        marking collector_number_uncertain=True.
        """
        mock_ocr_response = {
            "text": "Shivan Dragon",
            "confidence": 0.91,
            "processing_time_ms": 1800.0,
            "candidates": [{"text": "Shivan Dragon", "confidence": 0.91, "bbox": None}],
            "region_used": "auto",
            "image_dimensions": [756, 1058],
            "detected_language": "en",
            "set_info": {
                "set_code": "7ED",
                "collector_number": "20",
                "set_code_candidates": ["7ED"],
                "raw_text": "7ED·EN 20",
            },
        }

        # set+number 20 resolves to a different card
        mock_found_card = {"name": "Serra Angel", "collector_number": "20"}
        mock_sets_response = {"sets": [{"set_id": "7ED", "card_count": 350}]}
        # Search by name in set finds nothing above threshold
        mock_search_result = {"items": []}

        with (
            patch("bff_service.api.routes.ocr.OCRServiceClient") as MockOCR,
            patch("bff_service.api.routes.ocr.SearchServiceClient") as MockSearch,
        ):
            mock_ocr = MagicMock()
            mock_ocr.extract_text = AsyncMock(return_value=mock_ocr_response)
            mock_ocr.close = AsyncMock()
            MockOCR.return_value = mock_ocr

            mock_search = MagicMock()
            mock_search.get_sets = AsyncMock(return_value=mock_sets_response)
            mock_search.find_by_set_and_number = AsyncMock(return_value=mock_found_card)
            mock_search.search = AsyncMock(return_value=mock_search_result)
            mock_search.find_by_any_translated_name = AsyncMock(return_value=[])
            mock_search.close = AsyncMock()
            MockSearch.return_value = mock_search

            client = TestClient(app_with_auth)
            response = client.post(
                "/api/v1/ocr/extract",
                json={"image": sample_image_base64, "region": "auto"},
            )

            assert response.status_code == 200
            data = response.json()
            set_info = data["set_info"]
            assert set_info.get("collector_number_uncertain") is True

    @pytest.mark.asyncio
    async def test_detected_language_propagated_in_response(
        self, app_with_auth: FastAPI, sample_image_base64: str
    ) -> None:
        """Test that detected_language from OCR service is included in BFF response."""
        mock_ocr_response = {
            "text": "Éclat de Foudre",
            "confidence": 0.88,
            "processing_time_ms": 1200.0,
            "candidates": [],
            "region_used": "auto",
            "detected_language": "fr",
            "set_info": None,
        }

        with patch("bff_service.api.routes.ocr.OCRServiceClient") as MockOCR:
            mock_ocr = MagicMock()
            mock_ocr.extract_text = AsyncMock(return_value=mock_ocr_response)
            mock_ocr.close = AsyncMock()
            MockOCR.return_value = mock_ocr

            client = TestClient(app_with_auth)
            response = client.post(
                "/api/v1/ocr/extract",
                json={"image": sample_image_base64, "region": "auto"},
            )

            assert response.status_code == 200
            data = response.json()
            assert data["detected_language"] == "fr"


class TestCanonicalNameResolution:
    """Tests for Phase 2 canonical name resolution via printed_name_* columns.

    When detected_language is non-English and the Search service returns
    a translated name match, the BFF populates 'canonical_name' in the
    OCR response with the English name from the catalog.
    """

    @pytest.mark.asyncio
    async def test_canonical_name_resolved_for_spanish_card(
        self, app_with_auth: FastAPI, sample_image_base64: str
    ) -> None:
        """Spanish card: canonical_name is resolved from printed_name_es.

        OCR detects "Dragón de Shivan" (Spanish). The BFF calls
        find_by_translated_name and gets back "Shivan Dragon" as canonical.
        The set+number validation then uses "Shivan Dragon" for fuzzy match.
        """
        mock_ocr_response = {
            "text": "Dragón de Shivan",
            "confidence": 0.92,
            "processing_time_ms": 1800.0,
            "candidates": [{"text": "Dragón de Shivan", "confidence": 0.92, "bbox": None}],
            "region_used": "auto",
            "image_dimensions": [756, 1058],
            "detected_language": "es",
            "set_info": {
                "set_code": "7ED",
                "collector_number": "181",
                "set_code_candidates": ["7ED"],
                "raw_text": "7ED·EN 181",
            },
        }

        mock_sets_response = {"sets": [{"set_id": "7ED", "card_count": 350}]}
        # find_by_translated_name returns Shivan Dragon with its Spanish printed name
        mock_translation_result = [
            {"name": "Shivan Dragon", "printed_name_es": "Dragón de Shivan"}
        ]
        # set+number 181 in 7ED is Shivan Dragon — canonical name matches perfectly
        mock_found_card = {"name": "Shivan Dragon", "collector_number": "181"}

        with (
            patch("bff_service.api.routes.ocr.OCRServiceClient") as MockOCR,
            patch("bff_service.api.routes.ocr.SearchServiceClient") as MockSearch,
        ):
            mock_ocr = MagicMock()
            mock_ocr.extract_text = AsyncMock(return_value=mock_ocr_response)
            mock_ocr.close = AsyncMock()
            MockOCR.return_value = mock_ocr

            mock_search = MagicMock()
            mock_search.find_by_translated_name = AsyncMock(return_value=mock_translation_result)
            mock_search.get_sets = AsyncMock(return_value=mock_sets_response)
            mock_search.find_by_set_and_number = AsyncMock(return_value=mock_found_card)
            mock_search.search = AsyncMock(return_value={"items": []})
            mock_search.close = AsyncMock()
            MockSearch.return_value = mock_search

            client = TestClient(app_with_auth)
            response = client.post(
                "/api/v1/ocr/extract",
                json={"image": sample_image_base64, "region": "auto"},
            )

            assert response.status_code == 200
            data = response.json()

            # canonical_name must be populated with the English name
            assert data.get("canonical_name") == "Shivan Dragon"
            # text must remain the original OCR output (Spanish)
            assert data["text"] == "Dragón de Shivan"
            # collector_number must NOT be uncertain — Shivan Dragon matched perfectly
            set_info = data.get("set_info", {})
            assert set_info.get("collector_number_uncertain") is not True
            assert set_info["collector_number"] == "181"

    @pytest.mark.asyncio
    async def test_no_canonical_name_when_translations_not_available(
        self, app_with_auth: FastAPI, sample_image_base64: str
    ) -> None:
        """When translations not yet imported, canonical_name is absent.

        find_by_translated_name returns empty → _resolve_canonical_name returns None.
        BFF falls back to Phase 1 behavior (trust set+number for non-English).
        """
        mock_ocr_response = {
            "text": "Dragón de Shivan",
            "confidence": 0.92,
            "processing_time_ms": 1800.0,
            "candidates": [],
            "region_used": "auto",
            "detected_language": "es",
            "set_info": {
                "set_code": "7ED",
                "collector_number": "181",
                "set_code_candidates": ["7ED"],
                "raw_text": "7ED·EN 181",
            },
        }

        mock_sets_response = {"sets": [{"set_id": "7ED", "card_count": 350}]}
        # Translation lookup returns empty (columns not populated)
        mock_translation_result: list = []
        # set+number lookup returns the card anyway
        mock_found_card = {"name": "Shivan Dragon", "collector_number": "181"}

        with (
            patch("bff_service.api.routes.ocr.OCRServiceClient") as MockOCR,
            patch("bff_service.api.routes.ocr.SearchServiceClient") as MockSearch,
        ):
            mock_ocr = MagicMock()
            mock_ocr.extract_text = AsyncMock(return_value=mock_ocr_response)
            mock_ocr.close = AsyncMock()
            MockOCR.return_value = mock_ocr

            mock_search = MagicMock()
            mock_search.find_by_translated_name = AsyncMock(return_value=mock_translation_result)
            mock_search.get_sets = AsyncMock(return_value=mock_sets_response)
            mock_search.find_by_set_and_number = AsyncMock(return_value=mock_found_card)
            mock_search.search = AsyncMock(return_value={"items": []})
            mock_search.close = AsyncMock()
            MockSearch.return_value = mock_search

            client = TestClient(app_with_auth)
            response = client.post(
                "/api/v1/ocr/extract",
                json={"image": sample_image_base64, "region": "auto"},
            )

            assert response.status_code == 200
            data = response.json()

            # canonical_name should be absent or None (no translation available)
            assert data.get("canonical_name") is None
            # Phase 1 still applies: non-English card trusts set+number
            set_info = data.get("set_info", {})
            assert set_info.get("collector_number_uncertain") is not True

    @pytest.mark.asyncio
    async def test_english_card_no_translation_lookup(
        self, app_with_auth: FastAPI, sample_image_base64: str
    ) -> None:
        """English cards skip the translation lookup entirely."""
        mock_ocr_response = {
            "text": "Lightning Bolt",
            "confidence": 0.97,
            "processing_time_ms": 900.0,
            "candidates": [],
            "region_used": "top",
            "detected_language": "en",
            "set_info": None,
        }

        with patch("bff_service.api.routes.ocr.OCRServiceClient") as MockOCR:
            mock_ocr = MagicMock()
            mock_ocr.extract_text = AsyncMock(return_value=mock_ocr_response)
            mock_ocr.close = AsyncMock()
            MockOCR.return_value = mock_ocr

            # SearchServiceClient should NOT be created at all for English cards
            # (no set_info → no set validation, no set+number lookup)
            with patch("bff_service.api.routes.ocr.SearchServiceClient") as MockSearch:
                mock_search = MagicMock()
                mock_search.close = AsyncMock()
                MockSearch.return_value = mock_search

                client = TestClient(app_with_auth)
                response = client.post(
                    "/api/v1/ocr/extract",
                    json={"image": sample_image_base64, "region": "top"},
                )

                assert response.status_code == 200
                data = response.json()

                # No canonical_name for English
                assert data.get("canonical_name") is None
                # find_by_translated_name must never be called for English
                assert mock_search.find_by_translated_name.call_count == 0


class TestAnyLangFallback:
    """Tests for Phase 2b: any-language fallback for Pre-Modern cards.

    When no set_code is detected AND detected_language='en' (misdetected),
    the BFF calls find_by_any_translated_name to resolve names like
    "Tolsimir Sangrelobo" (no accents → misdetected as English).
    """

    @pytest.mark.asyncio
    async def test_no_accent_spanish_name_resolved_via_any_lang(
        self, app_with_auth: FastAPI, sample_image_base64: str
    ) -> None:
        """Pre-Modern card with no-accent Spanish name is resolved via any-lang fallback.

        "Tolsimir Sangrelobo" has no accents → detected as 'en'.
        With no set_code, Phase 2b tries find_by_any_translated_name.
        """
        mock_ocr_response = {
            "text": "Tolsimir Sangrelobo",
            "confidence": 0.88,
            "processing_time_ms": 850.0,
            "candidates": [],
            "region_used": "top",
            "detected_language": "en",  # Misdetected — no accents in the name
            "set_info": None,            # Pre-Modern: no set code
        }
        mock_translation_result = [
            {
                "name": "Tolsimir Wolfblood",
                "set_code": "rav",
                "printed_name_es": "Tolsimir Sangrelobo",
                "printed_name_fr": None,
                "printed_name_de": None,
            }
        ]
        mock_semantic_result = {
            "items": [{"id": "abc", "canonical_name": "Tolsimir Wolfblood", "similarity": 0.85}],
        }

        with patch("bff_service.api.routes.ocr.OCRServiceClient") as MockOCR, \
             patch("bff_service.api.routes.ocr.SearchServiceClient") as MockSearch, \
             patch("bff_service.api.routes.ocr.VectorServiceClient") as MockVector:

            mock_ocr = MagicMock()
            mock_ocr.extract_text = AsyncMock(return_value=mock_ocr_response)
            mock_ocr.close = AsyncMock()
            MockOCR.return_value = mock_ocr

            mock_search = MagicMock()
            mock_search.find_by_translated_name = AsyncMock(return_value=[])
            mock_search.find_by_any_translated_name = AsyncMock(return_value=mock_translation_result)
            mock_search.close = AsyncMock()
            MockSearch.return_value = mock_search

            mock_vector = MagicMock()
            mock_vector.semantic_search = AsyncMock(return_value=mock_semantic_result)
            mock_vector.close = AsyncMock()
            MockVector.return_value = mock_vector

            from starlette.testclient import TestClient
            client = TestClient(app_with_auth)
            response = client.post(
                "/api/v1/ocr/extract",
                json={"image": sample_image_base64, "region": "auto"},
            )

            assert response.status_code == 200
            data = response.json()

            # canonical_name must be resolved to the English name
            assert data.get("canonical_name") == "Tolsimir Wolfblood"
            # find_by_any_translated_name must have been called
            mock_search.find_by_any_translated_name.assert_called_once()

    @pytest.mark.asyncio
    async def test_any_lang_fallback_not_called_when_set_code_present(
        self, app_with_auth: FastAPI, sample_image_base64: str
    ) -> None:
        """Modern cards with set_code skip the any-lang fallback entirely."""
        mock_ocr_response = {
            "text": "Tolsimir Sangrelobo",
            "confidence": 0.88,
            "processing_time_ms": 850.0,
            "candidates": [],
            "region_used": "top",
            "detected_language": "en",
            "set_info": {
                "set_code": "rav",
                "collector_number": "191",
                "set_code_candidates": [],
                "collector_number_uncertain": False,
            },
        }

        with patch("bff_service.api.routes.ocr.OCRServiceClient") as MockOCR, \
             patch("bff_service.api.routes.ocr.SearchServiceClient") as MockSearch:

            mock_ocr = MagicMock()
            mock_ocr.extract_text = AsyncMock(return_value=mock_ocr_response)
            mock_ocr.close = AsyncMock()
            MockOCR.return_value = mock_ocr

            mock_search = MagicMock()
            mock_search.find_by_any_translated_name = AsyncMock(return_value=[])
            mock_search.validate_set_codes = AsyncMock(return_value=mock_ocr_response["set_info"])
            mock_search.find_by_set_and_number = AsyncMock(return_value=None)
            mock_search.search = AsyncMock(return_value={"items": []})
            mock_search.close = AsyncMock()
            MockSearch.return_value = mock_search

            from starlette.testclient import TestClient
            client = TestClient(app_with_auth)
            response = client.post(
                "/api/v1/ocr/extract",
                json={"image": sample_image_base64, "region": "auto"},
            )

            assert response.status_code == 200
            # any-lang fallback must NOT be called when set_code is present
            mock_search.find_by_any_translated_name.assert_not_called()


class TestEnglishFuzzyFallback:
    """Tests para la Fase 2c: corrección fuzzy de nombres en inglés.

    Con Tesseract, los nombres en inglés pueden tener ruido (tokens de maná,
    sustituciones de caracteres). _resolve_english_name_fuzzy corrige el texto
    buscando el nombre más cercano en el catálogo antes de la Fase 4.
    """

    def _make_ocr_response(self, text: str, lang: str = "en") -> dict:
        return {
            "text": text,
            "confidence": 0.85,
            "processing_time_ms": 120.0,
            "candidates": [{"text": text, "confidence": 0.85, "bbox": None}],
            "region_used": "auto",
            "image_dimensions": [756, 1058],
            "detected_language": lang,
            "set_info": {
                "set_code": "LTR",
                "collector_number": "60",
                "set_code_candidates": ["LTR"],
                "raw_text": "LTR 60",
            },
        }

    def test_english_fuzzy_corrects_noisy_name(
        self, app_with_auth: FastAPI, sample_image_base64: str
    ) -> None:
        """Si el OCR devuelve ruido en inglés, se corrige al nombre canónico."""
        mock_ocr_response = self._make_ocr_response("Lghtning Bolt", lang="en")
        mock_search_result = {"items": [{"name": "Lightning Bolt", "confidence": 0.95}]}
        mock_sets_response = {"sets": [{"set_id": "LTR", "card_count": 300}]}

        with (
            patch("bff_service.api.routes.ocr.OCRServiceClient") as MockOCR,
            patch("bff_service.api.routes.ocr.SearchServiceClient") as MockSearch,
        ):
            mock_ocr = MagicMock()
            mock_ocr.extract_text = AsyncMock(return_value=mock_ocr_response)
            mock_ocr.close = AsyncMock()
            MockOCR.return_value = mock_ocr

            mock_search = MagicMock()
            mock_search.search = AsyncMock(return_value=mock_search_result)
            mock_search.get_sets = AsyncMock(return_value=mock_sets_response)
            mock_search.find_by_set_and_number = AsyncMock(return_value={"name": "Lightning Bolt"})
            mock_search.find_by_translated_name = AsyncMock(return_value=[])
            mock_search.find_by_any_translated_name = AsyncMock(return_value=[])
            mock_search.close = AsyncMock()
            MockSearch.return_value = mock_search

            client = TestClient(app_with_auth)
            response = client.post(
                "/api/v1/ocr/extract",
                json={"image": sample_image_base64, "region": "auto"},
            )

        assert response.status_code == 200
        data = response.json()
        assert data["text"] == "Lightning Bolt"
        assert data.get("canonical_name") == "Lightning Bolt"

    def test_english_fuzzy_no_match_keeps_original(
        self, app_with_auth: FastAPI, sample_image_base64: str
    ) -> None:
        """Si no hay match en el catálogo, se mantiene el texto OCR original."""
        mock_ocr_response = self._make_ocr_response("Correct Card Name", lang="en")
        mock_sets_response = {"sets": [{"set_id": "LTR", "card_count": 300}]}

        with (
            patch("bff_service.api.routes.ocr.OCRServiceClient") as MockOCR,
            patch("bff_service.api.routes.ocr.SearchServiceClient") as MockSearch,
        ):
            mock_ocr = MagicMock()
            mock_ocr.extract_text = AsyncMock(return_value=mock_ocr_response)
            mock_ocr.close = AsyncMock()
            MockOCR.return_value = mock_ocr

            mock_search = MagicMock()
            mock_search.search = AsyncMock(return_value={"items": []})
            mock_search.get_sets = AsyncMock(return_value=mock_sets_response)
            mock_search.find_by_set_and_number = AsyncMock(return_value=None)
            mock_search.find_by_translated_name = AsyncMock(return_value=[])
            mock_search.find_by_any_translated_name = AsyncMock(return_value=[])
            mock_search.close = AsyncMock()
            MockSearch.return_value = mock_search

            client = TestClient(app_with_auth)
            response = client.post(
                "/api/v1/ocr/extract",
                json={"image": sample_image_base64, "region": "auto"},
            )

        assert response.status_code == 200
        data = response.json()
        assert data["text"] == "Correct Card Name"

    def test_english_fuzzy_skipped_for_non_english(
        self, app_with_auth: FastAPI, sample_image_base64: str
    ) -> None:
        """Para cartas no inglesas, la Fase 2c no corre (evita búsqueda redundante)."""
        mock_ocr_response = self._make_ocr_response("Rayo de luz", lang="es")
        mock_ocr_response["set_info"] = None
        mock_sets_response = {"sets": []}

        with (
            patch("bff_service.api.routes.ocr.OCRServiceClient") as MockOCR,
            patch("bff_service.api.routes.ocr.SearchServiceClient") as MockSearch,
        ):
            mock_ocr = MagicMock()
            mock_ocr.extract_text = AsyncMock(return_value=mock_ocr_response)
            mock_ocr.close = AsyncMock()
            MockOCR.return_value = mock_ocr

            mock_search = MagicMock()
            mock_search.search = AsyncMock(return_value={"items": []})
            mock_search.get_sets = AsyncMock(return_value=mock_sets_response)
            mock_search.find_by_translated_name = AsyncMock(return_value=[])
            mock_search.find_by_any_translated_name = AsyncMock(return_value=[])
            mock_search.close = AsyncMock()
            MockSearch.return_value = mock_search

            client = TestClient(app_with_auth)
            response = client.post(
                "/api/v1/ocr/extract",
                json={"image": sample_image_base64, "region": "auto"},
            )

        assert response.status_code == 200
        # Para es, search NO debe llamarse para la Fase 2c (puede llamarse para Fase 2b)
        # Lo verificamos indirectamente: el texto no fue "corregido" a nada del catálogo
        data = response.json()
        assert data["text"] == "Rayo de luz"

    def test_english_fuzzy_failure_is_graceful(
        self, app_with_auth: FastAPI, sample_image_base64: str
    ) -> None:
        """Si search falla en la Fase 2c, el endpoint retorna 200 con el texto original."""
        mock_ocr_response = self._make_ocr_response("Force of Will", lang="en")
        mock_sets_response = {"sets": [{"set_id": "LTR", "card_count": 300}]}

        with (
            patch("bff_service.api.routes.ocr.OCRServiceClient") as MockOCR,
            patch("bff_service.api.routes.ocr.SearchServiceClient") as MockSearch,
        ):
            mock_ocr = MagicMock()
            mock_ocr.extract_text = AsyncMock(return_value=mock_ocr_response)
            mock_ocr.close = AsyncMock()
            MockOCR.return_value = mock_ocr

            mock_search = MagicMock()
            mock_search.search = AsyncMock(side_effect=Exception("search service down"))
            mock_search.get_sets = AsyncMock(return_value=mock_sets_response)
            mock_search.find_by_set_and_number = AsyncMock(return_value=None)
            mock_search.find_by_translated_name = AsyncMock(return_value=[])
            mock_search.find_by_any_translated_name = AsyncMock(return_value=[])
            mock_search.close = AsyncMock()
            MockSearch.return_value = mock_search

            client = TestClient(app_with_auth)
            response = client.post(
                "/api/v1/ocr/extract",
                json={"image": sample_image_base64, "region": "auto"},
            )

        assert response.status_code == 200
        data = response.json()
        assert data["text"] == "Force of Will"


class TestFuzzyMatchingAccentNormalization:
    """Tests unitarios para normalización de acentos en fuzzy matching."""

    def test_strip_accents_removes_combining_marks(self) -> None:
        """_strip_accents elimina diacríticos y preserva la letra base."""
        from bff_service.api.routes.ocr import _strip_accents

        assert _strip_accents("Canción") == "Cancion"
        assert _strip_accents("Mecaraña") == "Mecarana"
        assert _strip_accents("Dragón Ardiente") == "Dragon Ardiente"
        assert _strip_accents("Lightning Bolt") == "Lightning Bolt"

    def test_best_fuzzy_match_score_is_perfect_after_normalization(self) -> None:
        """Cuando OCR pierde acentos, el score fuzzy debe ser 100% tras normalización.

        Sin normalización: 'cancion del bosque' vs 'Canción del Bosque' → ~95%.
        Con normalización: ambos se reducen a 'cancion del bosque' → 100%.
        """
        from bff_service.api.routes.ocr import _best_fuzzy_match

        items = [{"name": "Forest Song", "printed_name_es": "Canción del Bosque"}]
        _, score = _best_fuzzy_match("cancion del bosque", items, "printed_name_es")

        assert score == 100

    @pytest.mark.asyncio
    async def test_extract_with_card_quad(
        self, app_with_auth: FastAPI, sample_image_base64: str
    ) -> None:
        """card_quad del cliente: se propaga al OCRServiceClient."""

        mock_response = {
            "text": "Lightning Bolt",
            "confidence": 0.95,
            "processing_time_ms": 500.0,
            "candidates": [],
            "region_used": "auto",
            "card_detected": True,
        }
        card_quad = [[10.0, 20.0], [300.0, 20.0], [300.0, 420.0], [10.0, 420.0]]

        with patch("bff_service.api.routes.ocr.OCRServiceClient") as MockClient:
            mock_client = MagicMock()
            mock_client.extract_text = AsyncMock(return_value=mock_response)
            mock_client.close = AsyncMock()
            MockClient.return_value = mock_client

            client = TestClient(app_with_auth)
            response = client.post(
                "/api/v1/ocr/extract",
                json={
                    "image": sample_image_base64,
                    "region": "auto",
                    "card_quad": card_quad,
                },
            )

            assert response.status_code == 200
            mock_client.extract_text.assert_called_once()
            call_kwargs = mock_client.extract_text.call_args.kwargs
            assert call_kwargs["card_quad"] == card_quad
            data = response.json()
            assert data["card_detected"] is True

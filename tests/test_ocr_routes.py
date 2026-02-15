"""Tests for OCR proxy routes."""

from uuid import UUID, uuid4
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from bff_service.api.dependencies import CurrentUser
from bff_service.api.routes.ocr import router as ocr_router


# ================================================================================
# Fixtures
# ================================================================================


@pytest.fixture
def mock_user() -> CurrentUser:
    """Create a mock authenticated user."""
    return CurrentUser(
        user_id=UUID("00000000-0000-0000-0000-000000000001"),
        tenant_id=UUID("00000000-0000-0000-0000-000000000001"),
        email="test@example.com",
        role="user",
    )


@pytest.fixture
def app_with_auth(mock_user: CurrentUser) -> FastAPI:
    """Create test app with OCR routes and auth."""
    from fastapi import Depends
    from bff_service.api.dependencies import get_current_user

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
        from bff_service.services.ocr_client import OCRServiceClient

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
        from bff_service.services.ocr_client import OCRServiceClient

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
            # Verify default region "top" was used
            mock_client.extract_text.assert_called_once()
            call_kwargs = mock_client.extract_text.call_args.kwargs
            assert call_kwargs["region"] == "top"

    @pytest.mark.asyncio
    async def test_extract_with_full_region(
        self, app_with_auth: FastAPI, sample_image_base64: str
    ) -> None:
        """Test extraction with full region."""
        from bff_service.services.ocr_client import OCRServiceClient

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
        from bff_service.services.ocr_client import OCRServiceClient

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

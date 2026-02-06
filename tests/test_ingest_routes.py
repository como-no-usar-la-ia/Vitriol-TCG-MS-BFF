"""Tests for Ingest proxy routes."""

from uuid import UUID, uuid4
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from bff_service.api.dependencies import CurrentUser
from bff_service.api.routes.ingest import router as ingest_router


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
    """Create test app with ingest routes and auth."""
    from fastapi import Depends
    from bff_service.api.dependencies import get_current_user

    app = FastAPI()

    # Mock auth dependency
    async def mock_get_current_user():
        return mock_user

    app.dependency_overrides[get_current_user] = mock_get_current_user
    app.include_router(ingest_router, prefix="/api/v1")

    return app


# ================================================================================
# POST /ingest Endpoint Tests
# ================================================================================


class TestSubmitIngestEndpoint:
    """Tests for POST /api/v1/ingest endpoint."""

    @pytest.mark.asyncio
    async def test_submit_ingestion_success(self, app_with_auth: FastAPI) -> None:
        """Test successful ingestion submission."""
        from bff_service.services.ingest_client import IngestServiceClient

        batch_id = uuid4()
        mock_response = {
            "batch_id": batch_id,
            "status": "pending",
            "item_count": 2,
            "message": "Ingestion batch accepted for processing",
        }

        with patch("bff_service.api.routes.ingest.IngestServiceClient") as MockClient:
            mock_client = MagicMock()
            mock_client.submit_ingestion = AsyncMock(return_value=mock_response)
            mock_client.close = AsyncMock()
            MockClient.return_value = mock_client

            client = TestClient(app_with_auth)
            response = client.post(
                "/api/v1/ingest",
                json={
                    "items": [
                        {"raw_text": "Lightning Bolt", "quantity": 1},
                        {"raw_text": "Black Lotus", "quantity": 1},
                    ]
                },
            )

            assert response.status_code == 202
            data = response.json()
            assert data["status"] == "pending"
            assert data["item_count"] == 2

    @pytest.mark.asyncio
    async def test_submit_ingestion_with_source(self, app_with_auth: FastAPI) -> None:
        """Test ingestion with custom source."""
        from bff_service.services.ingest_client import IngestServiceClient

        mock_response = {
            "batch_id": uuid4(),
            "status": "pending",
            "item_count": 1,
            "message": "Accepted",
        }

        with patch("bff_service.api.routes.ingest.IngestServiceClient") as MockClient:
            mock_client = MagicMock()
            mock_client.submit_ingestion = AsyncMock(return_value=mock_response)
            mock_client.close = AsyncMock()
            MockClient.return_value = mock_client

            client = TestClient(app_with_auth)
            response = client.post(
                "/api/v1/ingest",
                json={
                    "source": "scan",
                    "items": [{"raw_text": "Lightning Bolt", "quantity": 1}],
                },
            )

            assert response.status_code == 202
            mock_client.submit_ingestion.assert_called_once()
            call_kwargs = mock_client.submit_ingestion.call_args.kwargs
            assert call_kwargs["source"] == "scan"

    @pytest.mark.asyncio
    async def test_submit_ingestion_with_tcg(self, app_with_auth: FastAPI) -> None:
        """Test ingestion with TCG hint."""
        from bff_service.services.ingest_client import IngestServiceClient

        mock_response = {
            "batch_id": uuid4(),
            "status": "pending",
            "item_count": 1,
            "message": "Accepted",
        }

        with patch("bff_service.api.routes.ingest.IngestServiceClient") as MockClient:
            mock_client = MagicMock()
            mock_client.submit_ingestion = AsyncMock(return_value=mock_response)
            mock_client.close = AsyncMock()
            MockClient.return_value = mock_client

            client = TestClient(app_with_auth)
            response = client.post(
                "/api/v1/ingest",
                json={
                    "tcg": "pokemon",
                    "items": [{"raw_text": "Charizard", "quantity": 1}],
                },
            )

            assert response.status_code == 202
            call_kwargs = mock_client.submit_ingestion.call_args.kwargs
            assert call_kwargs["tcg"] == "pokemon"

    @pytest.mark.asyncio
    async def test_submit_ingestion_with_idempotency_key(
        self, app_with_auth: FastAPI
    ) -> None:
        """Test ingestion with idempotency key."""
        from bff_service.services.ingest_client import IngestServiceClient

        mock_response = {
            "batch_id": uuid4(),
            "status": "pending",
            "item_count": 1,
            "message": "Accepted",
        }

        with patch("bff_service.api.routes.ingest.IngestServiceClient") as MockClient:
            mock_client = MagicMock()
            mock_client.submit_ingestion = AsyncMock(return_value=mock_response)
            mock_client.close = AsyncMock()
            MockClient.return_value = mock_client

            client = TestClient(app_with_auth)
            response = client.post(
                "/api/v1/ingest",
                json={
                    "idempotency_key": "unique-key-123",
                    "items": [{"raw_text": "Lightning Bolt", "quantity": 1}],
                },
            )

            assert response.status_code == 202
            call_kwargs = mock_client.submit_ingestion.call_args.kwargs
            assert call_kwargs["idempotency_key"] == "unique-key-123"

    @pytest.mark.asyncio
    async def test_submit_ingestion_with_metadata(self, app_with_auth: FastAPI) -> None:
        """Test ingestion with item metadata."""
        from bff_service.services.ingest_client import IngestServiceClient

        mock_response = {
            "batch_id": uuid4(),
            "status": "pending",
            "item_count": 1,
            "message": "Accepted",
        }

        with patch("bff_service.api.routes.ingest.IngestServiceClient") as MockClient:
            mock_client = MagicMock()
            mock_client.submit_ingestion = AsyncMock(return_value=mock_response)
            mock_client.close = AsyncMock()
            MockClient.return_value = mock_client

            metadata = {"condition": "nm", "language": "en"}
            client = TestClient(app_with_auth)
            response = client.post(
                "/api/v1/ingest",
                json={
                    "items": [
                        {"raw_text": "Lightning Bolt", "quantity": 1, "metadata": metadata}
                    ],
                },
            )

            assert response.status_code == 202

    @pytest.mark.asyncio
    async def test_submit_ingestion_validation_error(
        self, app_with_auth: FastAPI
    ) -> None:
        """Test ingestion with empty items list."""
        client = TestClient(app_with_auth)
        response = client.post(
            "/api/v1/ingest",
            json={"items": []},  # Empty items should fail validation
        )

        assert response.status_code == 422

    @pytest.mark.asyncio
    async def test_submit_ingestion_invalid_source(self, app_with_auth: FastAPI) -> None:
        """Test ingestion with invalid source."""
        client = TestClient(app_with_auth)
        response = client.post(
            "/api/v1/ingest",
            json={
                "source": "invalid_source",
                "items": [{"raw_text": "Lightning Bolt", "quantity": 1}],
            },
        )

        assert response.status_code == 422


# ================================================================================
# GET /ingest/{batch_id} Endpoint Tests
# ================================================================================


class TestGetIngestStatusEndpoint:
    """Tests for GET /api/v1/ingest/{batch_id} endpoint."""

    @pytest.mark.asyncio
    async def test_get_ingestion_status_success(self, app_with_auth: FastAPI) -> None:
        """Test getting ingestion batch status."""
        from bff_service.services.ingest_client import IngestServiceClient

        batch_id = uuid4()
        mock_response = {
            "batch_id": batch_id,
            "status": "completed",
            "source": "paste",
            "total_items": 10,
            "resolved_items": 10,
            "failed_items": 0,
            "created_at": "2024-01-01T00:00:00Z",
            "started_at": "2024-01-01T00:00:01Z",
            "completed_at": "2024-01-01T00:00:05Z",
            "error_message": None,
        }

        with patch("bff_service.api.routes.ingest.IngestServiceClient") as MockClient:
            mock_client = MagicMock()
            mock_client.get_status = AsyncMock(return_value=mock_response)
            mock_client.close = AsyncMock()
            MockClient.return_value = mock_client

            client = TestClient(app_with_auth)
            response = client.get(f"/api/v1/ingest/{batch_id}")

            assert response.status_code == 200
            data = response.json()
            assert data["status"] == "completed"
            assert data["resolved_items"] == 10

    @pytest.mark.asyncio
    async def test_get_ingestion_status_not_found(self, app_with_auth: FastAPI) -> None:
        """Test getting non-existent batch returns 404."""
        from bff_service.services.ingest_client import IngestServiceClient

        with patch("bff_service.api.routes.ingest.IngestServiceClient") as MockClient:
            mock_client = MagicMock()
            mock_client.get_status = AsyncMock(return_value=None)
            mock_client.close = AsyncMock()
            MockClient.return_value = mock_client

            client = TestClient(app_with_auth)
            response = client.get(f"/api/v1/ingest/{uuid4()}")

            assert response.status_code == 404


# ================================================================================
# GET /ingest Endpoint Tests
# ================================================================================


class TestListIngestBatchesEndpoint:
    """Tests for GET /api/v1/ingest endpoint."""

    @pytest.mark.asyncio
    async def test_list_ingestion_batches_success(self, app_with_auth: FastAPI) -> None:
        """Test listing ingestion batches."""
        from bff_service.services.ingest_client import IngestServiceClient

        batch_id = uuid4()
        mock_response = {
            "items": [
                {
                    "batch_id": batch_id,
                    "status": "completed",
                    "source": "paste",
                    "total_items": 10,
                    "resolved_items": 10,
                    "failed_items": 0,
                    "created_at": "2024-01-01T00:00:00Z",
                }
            ],
            "total": 1,
            "page": 1,
            "limit": 50,
        }

        with patch("bff_service.api.routes.ingest.IngestServiceClient") as MockClient:
            mock_client = MagicMock()
            mock_client.list_batches = AsyncMock(return_value=mock_response)
            mock_client.close = AsyncMock()
            MockClient.return_value = mock_client

            client = TestClient(app_with_auth)
            response = client.get("/api/v1/ingest")

            assert response.status_code == 200
            data = response.json()
            assert len(data["items"]) == 1
            assert data["total"] == 1

    @pytest.mark.asyncio
    async def test_list_ingestion_batches_with_pagination(
        self, app_with_auth: FastAPI
    ) -> None:
        """Test listing batches with pagination."""
        from bff_service.services.ingest_client import IngestServiceClient

        mock_response = {
            "items": [],
            "total": 0,
            "page": 2,
            "limit": 25,
        }

        with patch("bff_service.api.routes.ingest.IngestServiceClient") as MockClient:
            mock_client = MagicMock()
            mock_client.list_batches = AsyncMock(return_value=mock_response)
            mock_client.close = AsyncMock()
            MockClient.return_value = mock_client

            client = TestClient(app_with_auth)
            response = client.get("/api/v1/ingest?page=2&limit=25")

            assert response.status_code == 200
            mock_client.list_batches.assert_called_once()
            call_kwargs = mock_client.list_batches.call_args.kwargs
            assert call_kwargs["page"] == 2
            assert call_kwargs["limit"] == 25

    @pytest.mark.asyncio
    async def test_list_ingestion_batches_with_status_filter(
        self, app_with_auth: FastAPI
    ) -> None:
        """Test listing batches with status filter."""
        from bff_service.services.ingest_client import IngestServiceClient

        mock_response = {
            "items": [],
            "total": 0,
            "page": 1,
            "limit": 50,
        }

        with patch("bff_service.api.routes.ingest.IngestServiceClient") as MockClient:
            mock_client = MagicMock()
            mock_client.list_batches = AsyncMock(return_value=mock_response)
            mock_client.close = AsyncMock()
            MockClient.return_value = mock_client

            client = TestClient(app_with_auth)
            response = client.get("/api/v1/ingest?status_filter=completed")

            assert response.status_code == 200
            call_kwargs = mock_client.list_batches.call_args.kwargs
            assert call_kwargs["status_filter"] == "completed"


# ================================================================================
# GET /ingest/health Endpoint Tests
# ================================================================================


class TestIngestHealthEndpoint:
    """Tests for GET /api/v1/ingest/health endpoint."""

    @pytest.mark.asyncio
    async def test_ingest_health_success(self, app_with_auth: FastAPI) -> None:
        """Test ingest service health check."""
        from bff_service.services.ingest_client import IngestServiceClient

        mock_response = {
            "status": "healthy",
            "service": "ingest-service",
            "version": "0.1.0",
        }

        with patch("bff_service.api.routes.ingest.IngestServiceClient") as MockClient:
            mock_client = MagicMock()
            mock_client.health_check = AsyncMock(return_value=mock_response)
            mock_client.close = AsyncMock()
            MockClient.return_value = mock_client

            client = TestClient(app_with_auth)
            response = client.get("/api/v1/ingest/health")

            assert response.status_code == 200
            data = response.json()
            assert data["status"] == "healthy"
            assert data["service"] == "ingest-service"

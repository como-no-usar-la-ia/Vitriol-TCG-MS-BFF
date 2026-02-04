"""Tests for batch API routes."""

from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from bff_service.api.dependencies import CurrentUser
from bff_service.api.routes.batch import router as batch_router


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
    """Create test app with batch routes and auth."""
    from fastapi import Depends
    from bff_service.api.dependencies import get_current_user

    app = FastAPI()

    # Mock auth dependency
    async def mock_get_current_user():
        return mock_user

    app.dependency_overrides[get_current_user] = mock_get_current_user
    app.include_router(batch_router, prefix="/api/v1")

    return app


# ================================================================================
# Batch Execute Endpoint Tests
# ================================================================================


class TestBatchExecuteEndpoint:
    """Tests for POST /api/v1/batch/execute endpoint."""

    @pytest.mark.asyncio
    async def test_batch_execute_success(self, app_with_auth: FastAPI) -> None:
        """Test successful batch execution."""
        from bff_service.api.schemas.batch import BatchResponse, BatchResult

        mock_results = [
            BatchResult(
                operation_id="op1",
                success=True,
                status_code=200,
                data={"id": "card1", "name": "Lightning Bolt"},
                duration_ms=45.2,
            ),
            BatchResult(
                operation_id="op2",
                success=True,
                status_code=200,
                data={"items": []},
                duration_ms=52.1,
            ),
        ]

        mock_response = BatchResponse(
            batch_id=str(uuid4()),
            results=mock_results,
            total_duration_ms=52.5,
            success_count=2,
            failure_count=0,
        )

        with patch("bff_service.services.batch_service.BatchService") as MockService:
            mock_service = MagicMock()
            mock_service.execute_batch = AsyncMock(return_value=mock_response)
            mock_service.close = AsyncMock()
            MockService.return_value = mock_service

            client = TestClient(app_with_auth)
            response = client.post(
                "/api/v1/batch/execute",
                json={
                    "operations": [
                        {
                            "operation_id": "op1",
                            "service": "catalog",
                            "method": "GET",
                            "path": "/catalog/items",
                            "params": {"name": "Lightning Bolt", "limit": 5},
                        },
                        {
                            "operation_id": "op2",
                            "service": "library",
                            "method": "GET",
                            "path": "/library/items",
                            "params": {"limit": 10},
                        },
                    ],
                    "timeout_seconds": 30.0,
                    "continue_on_error": True,
                },
            )

            assert response.status_code == 200
            data = response.json()
            assert "batch_id" in data
            assert "results" in data
            assert data["success_count"] == 2
            assert data["failure_count"] == 0

    @pytest.mark.asyncio
    async def test_batch_execute_partial_failure(self, app_with_auth: FastAPI) -> None:
        """Test batch execution with partial failures."""
        from bff_service.api.schemas.batch import BatchResponse, BatchResult

        mock_results = [
            BatchResult(
                operation_id="op1",
                success=True,
                status_code=200,
                data={"id": "card1"},
                duration_ms=45.0,
            ),
            BatchResult(
                operation_id="op2",
                success=False,
                status_code=404,
                error="Not found",
                duration_ms=50.0,
            ),
        ]

        mock_response = BatchResponse(
            batch_id=str(uuid4()),
            results=mock_results,
            total_duration_ms=50.0,
            success_count=1,
            failure_count=1,
        )

        with patch("bff_service.services.batch_service.BatchService") as MockService:
            mock_service = MagicMock()
            mock_service.execute_batch = AsyncMock(return_value=mock_response)
            mock_service.close = AsyncMock()
            MockService.return_value = mock_service

            client = TestClient(app_with_auth)
            response = client.post(
                "/api/v1/batch/execute",
                json={
                    "operations": [
                        {
                            "operation_id": "op1",
                            "service": "catalog",
                            "method": "GET",
                            "path": "/catalog/items",
                        },
                        {
                            "operation_id": "op2",
                            "service": "catalog",
                            "method": "GET",
                            "path": "/invalid/path",
                        },
                    ],
                },
            )

            assert response.status_code == 200
            data = response.json()
            assert data["success_count"] == 1
            assert data["failure_count"] == 1

    @pytest.mark.asyncio
    async def test_batch_execute_empty_operations(self, app_with_auth: FastAPI) -> None:
        """Test batch execution with empty operations list."""
        client = TestClient(app_with_auth)
        response = client.post(
            "/api/v1/batch/execute",
            json={
                "operations": [],
            },
        )

        # Schema validation should fail
        assert response.status_code == 422

    @pytest.mark.asyncio
    async def test_batch_execute_invalid_service(self, app_with_auth: FastAPI) -> None:
        """Test batch execution with invalid service name."""
        client = TestClient(app_with_auth)
        response = client.post(
            "/api/v1/batch/execute",
            json={
                "operations": [
                    {
                        "operation_id": "op1",
                        "service": "invalid_service",
                        "method": "GET",
                        "path": "/some/path",
                    },
                ],
            },
        )

        # Schema validation should fail
        assert response.status_code == 422

    @pytest.mark.asyncio
    async def test_batch_execute_invalid_method(self, app_with_auth: FastAPI) -> None:
        """Test batch execution with invalid HTTP method."""
        client = TestClient(app_with_auth)
        response = client.post(
            "/api/v1/batch/execute",
            json={
                "operations": [
                    {
                        "operation_id": "op1",
                        "service": "catalog",
                        "method": "INVALID",
                        "path": "/catalog/items",
                    },
                ],
            },
        )

        # Schema validation should fail
        assert response.status_code == 422


class TestBatchInfoEndpoint:
    """Tests for GET /api/v1/batch endpoint."""

    @pytest.mark.asyncio
    async def test_batch_info(self, app_with_auth: FastAPI) -> None:
        """Test batch API info endpoint."""
        client = TestClient(app_with_auth)
        response = client.get("/api/v1/batch")

        assert response.status_code == 200
        data = response.json()
        assert "max_operations" in data
        assert "default_timeout_seconds" in data
        assert "supported_services" in data
        assert "supported_methods" in data
        assert "features" in data
        assert "catalog" in data["supported_services"]
        assert "library" in data["supported_services"]


# ================================================================================
# Schema Tests
# ================================================================================


class TestBatchSchemas:
    """Tests for batch Pydantic schemas."""

    def test_batch_operation_schema(self) -> None:
        """Test BatchOperation schema validation."""
        from bff_service.api.schemas.batch import BatchOperation

        op = BatchOperation(
            operation_id="op1",
            service="catalog",
            method="GET",
            path="/catalog/items",
            params={"limit": 10},
        )

        assert op.operation_id == "op1"
        assert op.service == "catalog"
        assert op.method == "GET"
        assert op.params == {"limit": 10}

    def test_batch_operation_with_data(self) -> None:
        """Test BatchOperation with POST data."""
        from bff_service.api.schemas.batch import BatchOperation

        op = BatchOperation(
            operation_id="op1",
            service="library",
            method="POST",
            path="/library/items",
            data={
                "catalog_card_id": "__REDACTADO_TOKEN__",
                "quantity": 4,
            },
        )

        assert op.data == {
            "catalog_card_id": "__REDACTADO_TOKEN__",
            "quantity": 4,
        }

    def test_batch_request_schema(self) -> None:
        """Test BatchRequest schema validation."""
        from bff_service.api.schemas.batch import BatchRequest, BatchOperation

        operations = [
            BatchOperation(
                operation_id="op1",
                service="catalog",
                method="GET",
                path="/catalog/items",
            ),
        ]

        request = BatchRequest(
            operations=operations,
            timeout_seconds=60.0,
            continue_on_error=False,
        )

        assert len(request.operations) == 1
        assert request.timeout_seconds == 60.0
        assert request.continue_on_error is False

    def test_batch_result_schema(self) -> None:
        """Test BatchResult schema validation."""
        from bff_service.api.schemas.batch import BatchResult

        result = BatchResult(
            operation_id="op1",
            success=True,
            status_code=200,
            data={"id": "123"},
            duration_ms=45.5,
        )

        assert result.operation_id == "op1"
        assert result.success is True
        assert result.status_code == 200
        assert result.duration_ms == 45.5

    def test_batch_result_failure(self) -> None:
        """Test BatchResult with failure."""
        from bff_service.api.schemas.batch import BatchResult

        result = BatchResult(
            operation_id="op2",
            success=False,
            status_code=404,
            error="Not found",
            duration_ms=25.0,
        )

        assert result.success is False
        assert result.error == "Not found"

    def test_batch_response_schema(self) -> None:
        """Test BatchResponse schema validation."""
        from bff_service.api.schemas.batch import BatchResponse, BatchResult

        results = [
            BatchResult(
                operation_id="op1",
                success=True,
                status_code=200,
                data={},
                duration_ms=10.0,
            ),
            BatchResult(
                operation_id="op2",
                success=False,
                error="Error",
                duration_ms=5.0,
            ),
        ]

        response = BatchResponse(
            batch_id="batch-123",
            results=results,
            total_duration_ms=15.0,
            success_count=1,
            failure_count=1,
        )

        assert response.batch_id == "batch-123"
        assert len(response.results) == 2
        assert response.success_count == 1
        assert response.failure_count == 1

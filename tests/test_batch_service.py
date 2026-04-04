"""Tests for Batch service."""

from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from bff_service.services.batch_service import BatchService
from bff_service.api.schemas.batch import BatchRequest, BatchOperation


class TestBatchServiceInit:
    """Tests for BatchService initialization."""

    def test_init_with_clients(self) -> None:
        """Test initialization with provided clients."""
        catalog_client = MagicMock()
        library_client = MagicMock()

        service = BatchService(
            catalog_client=catalog_client,
            library_client=library_client,
            timeout_seconds=60.0,
        )

        assert service._catalog_client is catalog_client
        assert service._library_client is library_client
        assert service._timeout == 60.0

    def test_init_without_clients(self) -> None:
        """Test initialization without clients (lazy creation)."""
        service = BatchService()

        assert service._catalog_client is None
        assert service._library_client is None
        assert service._timeout == 30.0  # default

    def test_init_custom_timeout(self) -> None:
        """Test initialization with custom timeout."""
        service = BatchService(timeout_seconds=120.0)

        assert service._timeout == 120.0


class TestGetClient:
    """Tests for _get_client method."""

    def test_get_catalog_client(self) -> None:
        """Test getting catalog client."""
        service = BatchService()

        with patch("bff_service.services.batch_service.CatalogServiceClient") as mock_cls:
            mock_instance = MagicMock()
            mock_cls.return_value = mock_instance

            result = service._get_client("catalog")

            assert result is mock_instance
            assert service._catalog_client is mock_instance

    def test_get_library_client(self) -> None:
        """Test getting library client."""
        service = BatchService()

        with patch("bff_service.services.batch_service.LibraryServiceClient") as mock_cls:
            mock_instance = MagicMock()
            mock_cls.return_value = mock_instance

            result = service._get_client("library")

            assert result is mock_instance
            assert service._library_client is mock_instance

    def test_get_invalid_client(self) -> None:
        """Test getting invalid client."""
        service = BatchService()

        with pytest.raises(ValueError, match="Unknown service"):
            service._get_client("invalid")


class TestExecuteOperation:
    """Tests for _execute_operation method."""

    @pytest.fixture
    def service(self) -> BatchService:
        """Create batch service for testing."""
        catalog_client = MagicMock()
        library_client = MagicMock()

        # Mock close methods
        catalog_client.close = AsyncMock()
        library_client.close = AsyncMock()

        # Mock HTTP methods
        catalog_client.get = AsyncMock(return_value={"id": "card1"})
        library_client.get = AsyncMock(return_value={"items": []})

        return BatchService(
            catalog_client=catalog_client,
            library_client=library_client,
            timeout_seconds=5.0,
        )

    @pytest.mark.asyncio
    async def test_execute_get_operation_catalog(self, service: BatchService) -> None:
        """Test executing GET operation against catalog with correct call parameters."""
        from bff_service.api.schemas.batch import BatchOperation

        operation = BatchOperation(
            operation_id="op1",
            service="catalog",
            method="GET",
            path="/catalog/items",
            params={"name": "Lightning Bolt"},
        )

        tenant_id = str(uuid4())
        user_id = str(uuid4())

        result = await service._execute_operation(
            operation,
            tenant_id=tenant_id,
            user_id=user_id,
        )

        # Verifica resultado completo del wrapper
        assert result.success is True
        assert result.operation_id == "op1"
        assert result.status_code == 200
        assert result.duration_ms > 0

        # Verifica que se llamó al cliente correcto con los parámetros correctos
        service._catalog_client.get.assert_called_once()
        call = service._catalog_client.get.call_args
        assert call.args[0] == "/catalog/items"  # path es primer arg posicional
        assert call.kwargs["params"] == {"name": "Lightning Bolt"}
        assert call.kwargs["tenant_id"] == tenant_id
        assert call.kwargs["user_id"] == user_id

    @pytest.mark.asyncio
    async def test_execute_post_operation_library(self, service: BatchService) -> None:
        """Test executing POST operation against library."""
        from bff_service.api.schemas.batch import BatchOperation

        service._library_client.post = AsyncMock(return_value={"id": "item1"})

        operation = BatchOperation(
            operation_id="op2",
            service="library",
            method="POST",
            path="/library/items",
            data={"catalog_card_id": "__REDACTADO_TOKEN__", "quantity": 4},
        )

        result = await service._execute_operation(
            operation,
            tenant_id=str(uuid4()),
            user_id=str(uuid4()),
        )

        assert result.success is True
        assert result.data == {"id": "item1"}

    @pytest.mark.asyncio
    async def test_execute_put_operation(self, service: BatchService) -> None:
        """Test executing PUT operation."""
        from bff_service.api.schemas.batch import BatchOperation

        service._catalog_client.put = AsyncMock(return_value={"updated": True})

        operation = BatchOperation(
            operation_id="op3",
            service="catalog",
            method="PUT",
            path="/catalog/items/123",
            data={"name": "Updated"},
        )

        result = await service._execute_operation(
            operation,
            tenant_id=str(uuid4()),
            user_id=str(uuid4()),
        )

        assert result.success is True

    @pytest.mark.asyncio
    async def test_execute_delete_operation(self, service: BatchService) -> None:
        """Test executing DELETE operation."""
        from bff_service.api.schemas.batch import BatchOperation

        service._library_client.delete = AsyncMock(return_value=None)

        operation = BatchOperation(
            operation_id="op4",
            service="library",
            method="DELETE",
            path="/library/items/123",
        )

        result = await service._execute_operation(
            operation,
            tenant_id=str(uuid4()),
            user_id=str(uuid4()),
        )

        assert result.success is True
        assert result.data is None

    @pytest.mark.asyncio
    async def test_execute_operation_with_timeout_error(self, service: BatchService) -> None:
        """Test operation with timeout error."""
        from bff_service.services.base_client import ServiceTimeoutError
        from bff_service.api.schemas.batch import BatchOperation

        service._catalog_client.get = AsyncMock(
            side_effect=ServiceTimeoutError("Timeout", "catalog")
        )

        operation = BatchOperation(
            operation_id="op_timeout",
            service="catalog",
            method="GET",
            path="/catalog/items",
        )

        result = await service._execute_operation(
            operation,
            tenant_id=str(uuid4()),
            user_id=str(uuid4()),
        )

        assert result.success is False
        assert "Timeout" in result.error

    @pytest.mark.asyncio
    async def test_execute_operation_with_not_found(self, service: BatchService) -> None:
        """Test operation with 404 error."""
        from bff_service.services.base_client import NotFoundError
        from bff_service.api.schemas.batch import BatchOperation

        service._catalog_client.get = AsyncMock(
            side_effect=NotFoundError("Not found", "catalog", 404)
        )

        operation = BatchOperation(
            operation_id="op_404",
            service="catalog",
            method="GET",
            path="/catalog/notfound",
        )

        result = await service._execute_operation(
            operation,
            tenant_id=str(uuid4()),
            user_id=str(uuid4()),
        )

        assert result.success is False
        assert result.status_code == 404

    @pytest.mark.asyncio
    async def test_execute_operation_with_unexpected_error(self, service: BatchService) -> None:
        """Test operation with unexpected exception."""
        from bff_service.api.schemas.batch import BatchOperation

        service._catalog_client.get = AsyncMock(
            side_effect=RuntimeError("Unexpected error")
        )

        operation = BatchOperation(
            operation_id="op_error",
            service="catalog",
            method="GET",
            path="/catalog/items",
        )

        result = await service._execute_operation(
            operation,
            tenant_id=str(uuid4()),
            user_id=str(uuid4()),
        )

        assert result.success is False
        assert "Unexpected error" in result.error


class TestExecuteBatch:
    """Tests for execute_batch method."""

    @pytest.fixture
    def service(self) -> BatchService:
        """Create batch service for testing."""
        catalog_client = MagicMock()
        library_client = MagicMock()

        catalog_client.close = AsyncMock()
        library_client.close = AsyncMock()

        return BatchService(
            catalog_client=catalog_client,
            library_client=library_client,
            timeout_seconds=5.0,
        )

    @pytest.mark.asyncio
    async def test_execute_batch_success(self, service: BatchService) -> None:
        """Test successful batch execution."""
        from bff_service.api.schemas.batch import BatchOperation

        service._catalog_client.get = AsyncMock(return_value={"id": "card1"})
        service._library_client.get = AsyncMock(return_value={"items": []})

        operations = [
            BatchOperation(
                operation_id="op1",
                service="catalog",
                method="GET",
                path="/catalog/items",
            ),
            BatchOperation(
                operation_id="op2",
                service="library",
                method="GET",
                path="/library/items",
            ),
        ]

        request = BatchRequest(operations=operations, timeout_seconds=30.0)

        result = await service.execute_batch(
            request=request,
            tenant_id=str(uuid4()),
            user_id=str(uuid4()),
        )

        assert len(result.results) == 2
        assert result.success_count == 2
        assert result.failure_count == 0
        assert result.total_duration_ms > 0
        assert result.batch_id is not None

    @pytest.mark.asyncio
    async def test_execute_batch_with_failure(self, service: BatchService) -> None:
        """Test batch execution with one failure."""
        from bff_service.services.base_client import NotFoundError
        from bff_service.api.schemas.batch import BatchOperation

        service._catalog_client.get = AsyncMock(return_value={"id": "card1"})
        service._library_client.get = AsyncMock(
            side_effect=NotFoundError("Not found", "library", 404)
        )

        operations = [
            BatchOperation(
                operation_id="op1",
                service="catalog",
                method="GET",
                path="/catalog/items",
            ),
            BatchOperation(
                operation_id="op2",
                service="library",
                method="GET",
                path="/library/notfound",
            ),
        ]

        request = BatchRequest(operations=operations)

        result = await service.execute_batch(
            request=request,
            tenant_id=str(uuid4()),
            user_id=str(uuid4()),
        )

        assert len(result.results) == 2
        assert result.success_count == 1
        assert result.failure_count == 1

    @pytest.mark.asyncio
    async def test_execute_batch_empty_operations(self, service: BatchService) -> None:
        """Test batch execution with no operations."""
        # Pydantic will validate this before we get to execute_batch
        # So we test the ValueError path with a manually created request
        from bff_service.api.schemas.batch import BatchRequest, BatchOperation

        # Create with empty list - Pydantic should catch this
        with pytest.raises(Exception):  # Pydantic validation error
            BatchRequest(operations=[])

    @pytest.mark.asyncio
    async def test_execute_batch_timeout(self, service: BatchService) -> None:
        """Test batch execution with timeout."""
        import asyncio
        from bff_service.api.schemas.batch import BatchOperation

        # Create slow operation
        async def slow_operation(*args, **kwargs):
            await asyncio.sleep(10)
            return {}

        service._catalog_client.get = slow_operation

        operations = [
            BatchOperation(
                operation_id="op_slow",
                service="catalog",
                method="GET",
                path="/catalog/items",
            ),
        ]

        # Use timeout >= 1 as per schema (ge=1 constraint)
        request = BatchRequest(operations=operations, timeout_seconds=1.0)

        result = await service.execute_batch(
            request=request,
            tenant_id=str(uuid4()),
            user_id=str(uuid4()),
        )

        assert len(result.results) == 1
        assert result.results[0].success is False
        assert "timeout" in result.results[0].error.lower() or "Timeout" in result.results[0].error

    @pytest.mark.asyncio
    async def test_execute_batch_timeout(self, service: BatchService) -> None:
        """Test batch execution with timeout."""
        import asyncio
        from bff_service.api.schemas.batch import BatchOperation

        # Create slow operation
        async def slow_operation(*args, **kwargs):
            await asyncio.sleep(10)
            return {}

        service._catalog_client.get = slow_operation

        operations = [
            BatchOperation(
                operation_id="op_slow",
                service="catalog",
                method="GET",
                path="/catalog/items",
            ),
        ]

        request = BatchRequest(operations=operations, timeout_seconds=1.0)

        result = await service.execute_batch(
            request=request,
            tenant_id=str(uuid4()),
            user_id=str(uuid4()),
        )

        assert len(result.results) == 1
        assert result.results[0].success is False
        assert "timeout" in result.results[0].error.lower()


class TestClose:
    """Tests for close method."""

    @pytest.mark.asyncio
    async def test_close_with_clients(self) -> None:
        """Test closing service with clients."""
        catalog_client = MagicMock()
        library_client = MagicMock()

        service = BatchService(
            catalog_client=catalog_client,
            library_client=library_client,
        )

        # Mock close methods
        catalog_client.close = AsyncMock()
        library_client.close = AsyncMock()

        await service.close()

        catalog_client.close.assert_called_once()
        library_client.close.assert_called_once()

    @pytest.mark.asyncio
    async def test_close_without_clients(self) -> None:
        """Test closing service without clients."""
        service = BatchService()

        # Should not raise
        await service.close()
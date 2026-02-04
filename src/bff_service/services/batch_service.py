"""Batch service for executing multiple operations in parallel.

Provides functionality to execute multiple HTTP operations against downstream
services in parallel, with timeout handling and graceful degradation.
"""

import asyncio
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from structlog import get_logger

from bff_service.api.schemas.batch import (
    BatchOperation,
    BatchRequest,
    BatchResponse,
    BatchResult,
)
from bff_service.config import get_settings
from bff_service.services.base_client import (
    BaseServiceClient,
    BadRequestError,
    InternalServiceError,
    NotFoundError,
    ServiceClientError,
    ServiceTimeoutError,
    ServiceUnavailableError,
    UnauthorizedError,
)
from bff_service.services.catalog_client import CatalogServiceClient
from bff_service.services.library_client import LibraryServiceClient

logger = get_logger(__name__)


class BatchService:
    """Service for executing batch operations in parallel.

    Executes multiple operations against downstream services (Catalog, Library)
    with parallel execution, timeout handling, and partial failure support.
    """

    def __init__(
        self,
        catalog_client: CatalogServiceClient | None = None,
        library_client: LibraryServiceClient | None = None,
        timeout_seconds: float = 30.0,
    ) -> None:
        """Initialize batch service.

        Args:
            catalog_client: Catalog service client (auto-created if None)
            library_client: Library service client (auto-created if None)
            timeout_seconds: Default timeout for batch operations
        """
        self._catalog_client = catalog_client
        self._library_client = library_client
        self._timeout = timeout_seconds

    async def close(self) -> None:
        """Close service clients."""
        if self._catalog_client:
            await self._catalog_client.close()
        if self._library_client:
            await self._library_client.close()

    def _get_catalog_client(self) -> CatalogServiceClient:
        """Get or create catalog client.

        Returns:
            CatalogServiceClient instance
        """
        if self._catalog_client is None:
            self._catalog_client = CatalogServiceClient()
        return self._catalog_client

    def _get_library_client(self) -> LibraryServiceClient:
        """Get or create library client.

        Returns:
            LibraryServiceClient instance
        """
        if self._library_client is None:
            self._library_client = LibraryServiceClient()
        return self._library_client

    def _get_client(self, service: str) -> BaseServiceClient:
        """Get client for specified service.

        Args:
            service: Service name (catalog or library)

        Returns:
            BaseServiceClient instance

        Raises:
            ValueError: If service name is invalid
        """
        if service == "catalog":
            return self._get_catalog_client()
        if service == "library":
            return self._get_library_client()
        raise ValueError(f"Unknown service: {service}")

    async def _execute_operation(
        self,
        operation: BatchOperation,
        tenant_id: str,
        user_id: str,
    ) -> BatchResult:
        """Execute a single batch operation.

        Args:
            operation: Operation to execute
            tenant_id: Tenant ID for context
            user_id: User ID for context

        Returns:
            BatchResult with operation outcome
        """
        start = datetime.now(UTC)
        operation_id = operation.operation_id

        try:
            client = self._get_client(operation.service)

            # Build full URL path
            # The path should be relative to the service's base URL
            path = operation.path

            # Execute based on HTTP method
            if operation.method == "GET":
                response_data = await client.get(
                    path,
                    tenant_id=tenant_id,
                    user_id=user_id,
                    params=operation.params,
                )
            elif operation.method == "POST":
                response_data = await client.post(
                    path,
                    tenant_id=tenant_id,
                    user_id=user_id,
                    json_data=operation.data,
                )
            elif operation.method == "PUT":
                response_data = await client.put(
                    path,
                    tenant_id=tenant_id,
                    user_id=user_id,
                    json_data=operation.data,
                )
            elif operation.method == "PATCH":
                response_data = await client.patch(
                    path,
                    tenant_id=tenant_id,
                    user_id=user_id,
                    json_data=operation.data,
                )
            elif operation.method == "DELETE":
                response_data = await client.delete(
                    path,
                    tenant_id=tenant_id,
                    user_id=user_id,
                    params=operation.params,
                )
            else:
                raise ValueError(f"Unsupported HTTP method: {operation.method}")

            duration = (datetime.now(UTC) - start).total_seconds() * 1000

            logger.info(
                "Batch operation completed",
                operation_id=operation_id,
                service=operation.service,
                method=operation.method,
                path=operation.path,
                duration_ms=duration,
            )

            return BatchResult(
                operation_id=operation_id,
                success=True,
                status_code=200,
                data=response_data,
                duration_ms=duration,
            )

        except ServiceTimeoutError as e:
            duration = (datetime.now(UTC) - start).total_seconds() * 1000
            logger.warning(
                "Batch operation timeout",
                operation_id=operation_id,
                service=operation.service,
                path=operation.path,
                duration_ms=duration,
                error=str(e),
            )
            return BatchResult(
                operation_id=operation_id,
                success=False,
                status_code=e.status_code,
                error=f"Timeout: {e.message}",
                duration_ms=duration,
            )

        except (BadRequestError, UnauthorizedError, NotFoundError) as e:
            # Client errors - don't retry
            duration = (datetime.now(UTC) - start).total_seconds() * 1000
            logger.warning(
                "Batch operation client error",
                operation_id=operation_id,
                service=operation.service,
                path=operation.path,
                status_code=e.status_code,
                error=str(e),
            )
            return BatchResult(
                operation_id=operation_id,
                success=False,
                status_code=e.status_code,
                error=e.message,
                duration_ms=duration,
            )

        except (ServiceUnavailableError, InternalServiceError) as e:
            # Server errors
            duration = (datetime.now(UTC) - start).total_seconds() * 1000
            logger.error(
                "Batch operation server error",
                operation_id=operation_id,
                service=operation.service,
                path=operation.path,
                status_code=e.status_code,
                error=str(e),
            )
            return BatchResult(
                operation_id=operation_id,
                success=False,
                status_code=e.status_code,
                error=e.message,
                duration_ms=duration,
            )

        except ServiceClientError as e:
            duration = (datetime.now(UTC) - start).total_seconds() * 1000
            logger.error(
                "Batch operation error",
                operation_id=operation_id,
                service=operation.service,
                path=operation.path,
                error=str(e),
            )
            return BatchResult(
                operation_id=operation_id,
                success=False,
                status_code=e.status_code,
                error=e.message,
                duration_ms=duration,
            )

        except Exception as e:
            duration = (datetime.now(UTC) - start).total_seconds() * 1000
            logger.error(
                "Batch operation unexpected error",
                operation_id=operation_id,
                service=operation.service,
                path=operation.path,
                error=str(e),
                exc_info=True,
            )
            return BatchResult(
                operation_id=operation_id,
                success=False,
                status_code=None,
                error=f"Unexpected error: {str(e)}",
                duration_ms=duration,
            )

    async def execute_batch(
        self,
        request: BatchRequest,
        tenant_id: str,
        user_id: str,
    ) -> BatchResponse:
        """Execute batch operations in parallel.

        Args:
            request: Batch request with operations to execute
            tenant_id: Tenant ID for multi-tenancy
            user_id: User ID for context

        Returns:
            BatchResponse with aggregated results

        Raises:
            ValueError: If no operations provided
        """
        if not request.operations:
            raise ValueError("At least one operation must be provided")

        batch_id = str(uuid4())
        start = datetime.now(UTC)

        logger.info(
            "Executing batch operations",
            batch_id=batch_id,
            operation_count=len(request.operations),
            timeout_seconds=request.timeout_seconds,
            continue_on_error=request.continue_on_error,
        )

        # Create tasks for all operations
        tasks = [
            self._execute_operation(op, tenant_id, user_id)
            for op in request.operations
        ]

        # Execute all operations in parallel with timeout
        try:
            results = await asyncio.wait_for(
                asyncio.gather(*tasks, return_exceptions=True),
                timeout=request.timeout_seconds,
            )
        except asyncio.TimeoutError:
            logger.warning(
                "Batch operations timeout",
                batch_id=batch_id,
                timeout_seconds=request.timeout_seconds,
            )
            # Create timeout results for all operations
            duration = (datetime.now(UTC) - start).total_seconds() * 1000
            results = [
                BatchResult(
                    operation_id=op.operation_id,
                    success=False,
                    error=f"Batch timeout after {request.timeout_seconds}s",
                    duration_ms=duration,
                )
                for op in request.operations
            ]

        # Process results, handling any exceptions
        processed_results: list[BatchResult] = []
        success_count = 0
        failure_count = 0

        for i, result in enumerate(results):
            if isinstance(result, Exception):
                # Operation raised an exception
                processed_results.append(
                    BatchResult(
                        operation_id=request.operations[i].operation_id,
                        success=False,
                        error=str(result),
                        duration_ms=0,
                    )
                )
                failure_count += 1
            elif isinstance(result, BatchResult):
                processed_results.append(result)
                if result.success:
                    success_count += 1
                else:
                    failure_count += 1
            else:
                # Unexpected result type
                processed_results.append(
                    BatchResult(
                        operation_id=request.operations[i].operation_id,
                        success=False,
                        error="Unexpected result type",
                        duration_ms=0,
                    )
                )
                failure_count += 1

        total_duration = (datetime.now(UTC) - start).total_seconds() * 1000

        logger.info(
            "Batch operations completed",
            batch_id=batch_id,
            total_duration_ms=total_duration,
            success_count=success_count,
            failure_count=failure_count,
        )

        return BatchResponse(
            batch_id=batch_id,
            results=processed_results,
            total_duration_ms=total_duration,
            success_count=success_count,
            failure_count=failure_count,
        )


__all__ = ["BatchService"]

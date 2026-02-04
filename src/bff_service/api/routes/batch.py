"""Batch API routes for BFF Gateway.

Endpoints for executing multiple operations in a single HTTP request.
"""

from typing import Annotated

from fastapi import APIRouter, Query

from bff_service.api.dependencies import AuthCurrentUser
from bff_service.api.schemas.batch import (
    BatchRequest,
    BatchResponse,
)

router = APIRouter()


# ================================================================================
# Batch Execute Endpoint
# ================================================================================


@router.post(
    "/batch/execute",
    response_model=BatchResponse,
    tags=["Batch"],
    summary="Execute batch operations",
)
async def execute_batch(
    request: BatchRequest,
    user: AuthCurrentUser,
) -> BatchResponse:
    """Execute multiple operations in a single request.

    Executes multiple operations against downstream services (Catalog, Library)
    in parallel, with timeout handling and partial failure support.

    **Features:**
    - Parallel execution of all operations
    - Timeout handling for the entire batch
    - Graceful degradation when operations fail
    - Individual operation result tracking

    **Operations:**
    Each operation in the batch must specify:
    - `operation_id`: Unique identifier for the operation
    - `service`: Target service (catalog or library)
    - `method`: HTTP method (GET, POST, PUT, DELETE, PATCH)
    - `path`: API path (e.g., /catalog/items)
    - `params`: Query parameters (for GET requests)
    - `data`: Request body (for POST/PUT/PATCH requests)

    **Example Request:**
    ```json
    {
        "operations": [
            {
                "operation_id": "get_lightning_bolt",
                "service": "catalog",
                "method": "GET",
                "path": "/catalog/items",
                "params": {"name": "Lightning Bolt", "limit": 5}
            },
            {
                "operation_id": "get_library_items",
                "service": "library",
                "method": "GET",
                "path": "/library/items",
                "params": {"limit": 10}
            }
        ],
        "timeout_seconds": 30.0,
        "continue_on_error": true
    }
    ```

    **Example Response:**
    ```json
    {
        "batch_id": "550e8400-e29b-41d4-a716-446655440000",
        "results": [
            {
                "operation_id": "get_lightning_bolt",
                "success": true,
                "status_code": 200,
                "data": [...],
                "duration_ms": 45.2
            },
            {
                "operation_id": "get_library_items",
                "success": true,
                "status_code": 200,
                "data": [...],
                "duration_ms": 52.1
            }
        ],
        "total_duration_ms": 52.5,
        "success_count": 2,
        "failure_count": 0
    }
    ```

    Args:
        request: Batch request with operations
        user: Authenticated user from JWT

    Returns:
        BatchResponse with results from all operations

    Raises:
        400: Invalid request (no operations, invalid operation format)
        401: Not authenticated
        500: Internal server error
    """
    from bff_service.services.batch_service import BatchService

    service = BatchService(timeout_seconds=request.timeout_seconds)

    try:
        response = await service.execute_batch(
            request=request,
            tenant_id=str(user.tenant_id),
            user_id=str(user.user_id),
        )
        return response
    finally:
        await service.close()


@router.get(
    "/batch",
    tags=["Batch"],
    summary="Batch API information",
)
async def batch_info() -> dict:
    """Get information about the batch API.

    Returns metadata about the batch API including:
    - Maximum operations per batch
    - Default timeout
    - Supported services
    - Supported HTTP methods

    Returns:
        Dictionary with batch API metadata
    """
    from bff_service.config import get_settings

    settings = get_settings()

    return {
        "max_operations": getattr(settings, "batch_max_operations", 100),
        "default_timeout_seconds": getattr(settings, "batch_default_timeout_seconds", 30.0),
        "supported_services": ["catalog", "library"],
        "supported_methods": ["GET", "POST", "PUT", "DELETE", "PATCH"],
        "features": [
            "parallel_execution",
            "timeout_handling",
            "partial_failure_support",
            "operation_result_tracking",
        ],
    }


__all__ = ["router"]

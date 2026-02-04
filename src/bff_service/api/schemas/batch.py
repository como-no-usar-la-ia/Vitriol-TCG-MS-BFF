"""Batch operation schemas for BFF API Gateway.

Provides request/response models for batch API operations.
"""

from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field


class BatchOperation(BaseModel):
    """Single operation within a batch request.

    Represents one operation to execute against a downstream service.
    """

    operation_id: str = Field(
        ...,
        min_length=1,
        max_length=100,
        description="Unique ID for this operation within the batch",
    )
    service: str = Field(
        ...,
        pattern="^(catalog|library)$",
        description="Target service name (catalog or library)",
    )
    method: str = Field(
        ...,
        pattern="^(GET|POST|PUT|DELETE|PATCH)$",
        description="HTTP method to use",
    )
    path: str = Field(
        ...,
        min_length=1,
        max_length=500,
        description="API path (e.g., /catalog/items)",
    )
    params: dict[str, Any] = Field(
        default_factory=dict,
        description="Query parameters for GET requests",
    )
    data: dict[str, Any] | None = Field(
        default=None,
        description="Request body data for POST/PUT/PATCH requests",
    )

    model_config = {"json_schema_extra": {"examples": [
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
            "method": "POST",
            "path": "/library/items",
            "data": {
                "catalog_card_id": "__REDACTADO_TOKEN__",
                "quantity": 4,
                "condition": "near_mint",
            },
        },
    ]}}


class BatchRequest(BaseModel):
    """Request model for batch operations.

    Contains multiple operations to execute in parallel.
    """

    operations: list[BatchOperation] = Field(
        ...,
        min_length=1,
        max_length=100,
        description="Operations to execute in the batch",
    )
    timeout_seconds: float = Field(
        default=30.0,
        ge=1,
        le=300,
        description="Timeout for the entire batch operation in seconds",
    )
    continue_on_error: bool = Field(
        default=True,
        description="Continue executing remaining operations if one fails",
    )

    model_config = {"json_schema_extra": {"examples": [
        {
            "operations": [
                {
                    "operation_id": "get_card",
                    "service": "catalog",
                    "method": "GET",
                    "path": "/catalog/items",
                    "params": {"name": "Lightning Bolt", "limit": 5},
                },
                {
                    "operation_id": "get_library",
                    "service": "library",
                    "method": "GET",
                    "path": "/library/items",
                    "params": {"limit": 10},
                },
            ],
            "timeout_seconds": 30.0,
            "continue_on_error": True,
        },
    ]}}


class BatchResult(BaseModel):
    """Result of a single batch operation.

    Contains the outcome of executing one operation.
    """

    operation_id: str = Field(..., description="ID of the operation")
    success: bool = Field(..., description="Whether the operation succeeded")
    status_code: int | None = Field(
        default=None,
        description="HTTP status code if applicable",
    )
    data: Any | None = Field(
        default=None,
        description="Response data if successful",
    )
    error: str | None = Field(
        default=None,
        description="Error message if failed",
    )
    duration_ms: float = Field(
        ...,
        ge=0,
        description="Operation duration in milliseconds",
    )


class BatchResponse(BaseModel):
    """Response model for batch operations.

    Contains aggregated results from all operations.
    """

    batch_id: str = Field(
        ...,
        description="Unique identifier for this batch execution",
    )
    results: list[BatchResult] = Field(
        ...,
        min_length=1,
        max_length=100,
        description="Results from all operations",
    )
    total_duration_ms: float = Field(
        ...,
        ge=0,
        description="Total batch duration in milliseconds",
    )
    success_count: int = Field(
        ...,
        ge=0,
        description="Number of successful operations",
    )
    failure_count: int = Field(
        ...,
        ge=0,
        description="Number of failed operations",
    )


__all__ = [
    "BatchOperation",
    "BatchRequest",
    "BatchResponse",
    "BatchResult",
]

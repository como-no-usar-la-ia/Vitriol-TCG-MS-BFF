"""Categorized logging helpers for BFF service.

Provides structured logging functions for different event types:
- Request logging: HTTP request/response lifecycle
- Query logging: Downstream service calls
- Workflow logging: Business events and operations
- Audit logging: Security and compliance events
- WebSocket logging: WebSocket connection events

All functions automatically include context from structlog.contextvars:
- request_id: Unique identifier for the request
- correlation_id: Correlation ID for distributed tracing
- tenant_id: Multi-tenant identifier
- user_id: Authenticated user ID
"""

from uuid import UUID

import structlog

logger = structlog.get_logger(__name__)


def log_request_event(
    event: str,
    method: str,
    path: str,
    status_code: int | None = None,
    duration_ms: int | None = None,
    query_string: str | None = None,
    client_ip: str | None = None,
    user_agent: str | None = None,
    **kwargs,
) -> None:
    """Log HTTP request event.

    Args:
        event: Event name (request_started, request_completed, request_failed)
        method: HTTP method (GET, POST, etc.)
        path: Request path
        status_code: HTTP status code (if completed)
        duration_ms: Request duration in milliseconds (if completed)
        query_string: Query string (optional)
        client_ip: Client IP address
        user_agent: User agent string
        **kwargs: Additional fields to include in log
    """
    log_data = {
        "log_type": "request",
        "method": method,
        "path": path,
    }

    if status_code is not None:
        log_data["status_code"] = status_code
    if duration_ms is not None:
        log_data["duration_ms"] = duration_ms
    if query_string is not None:
        log_data["query_string"] = query_string
    if client_ip is not None:
        log_data["client_ip"] = client_ip
    if user_agent is not None:
        log_data["user_agent"] = user_agent

    log_data.update(kwargs)

    # Use warning level for 5xx errors
    log_level = "warning" if status_code and status_code >= 500 else "info"
    getattr(logger, log_level)(event, **log_data)


def log_query_event(
    event: str,
    target_service: str,
    method: str,
    path: str,
    status_code: int | None = None,
    duration_ms: int | None = None,
    attempt: int = 1,
    error: str | None = None,
    **kwargs,
) -> None:
    """Log downstream service query event.

    Args:
        event: Event name (query_started, query_completed, query_failed, query_retry)
        target_service: Target service name (catalog, library, search, ingest)
        method: HTTP method
        path: Request path
        status_code: HTTP status code (if completed)
        duration_ms: Request duration in milliseconds
        attempt: Retry attempt number
        error: Error message (if failed)
        **kwargs: Additional fields to include in log
    """
    log_data = {
        "log_type": "query",
        "target_service": target_service,
        "method": method,
        "path": path,
        "attempt": attempt,
    }

    if status_code is not None:
        log_data["status_code"] = status_code
    if duration_ms is not None:
        log_data["duration_ms"] = duration_ms
    if error is not None:
        log_data["error"] = error

    log_data.update(kwargs)

    # Use warning level for 4xx/5xx or errors
    log_level = "info"
    if status_code and status_code >= 400:
        log_level = "warning"
    if error:
        log_level = "warning"

    getattr(logger, log_level)(event, **log_data)


def log_workflow_event(
    event: str,
    workflow: str,
    entity_type: str | None = None,
    entity_id: str | UUID | None = None,
    **kwargs,
) -> None:
    """Log workflow event.

    Args:
        event: Event name (item_added, item_updated, location_created, etc.)
        workflow: Workflow name (library_management, search, aggregation, etc.)
        entity_type: Type of entity (library_item, location, catalog_card, etc.)
        entity_id: Entity identifier
        **kwargs: Additional fields to include in log
    """
    log_data = {
        "log_type": "workflow",
        "workflow": workflow,
    }

    if entity_type is not None:
        log_data["entity_type"] = entity_type
    if entity_id is not None:
        log_data["entity_id"] = str(entity_id) if isinstance(entity_id, UUID) else entity_id

    log_data.update(kwargs)

    logger.info(event, **log_data)


def log_audit_event(
    event: str,
    event_category: str = "general",
    success: bool = True,
    reason: str | None = None,
    **kwargs,
) -> None:
    """Log audit event (also written to database by AuditService).

    Args:
        event: Event name (login_success, item_deleted, permission_denied, etc.)
        event_category: Event category (auth, workflow, security)
        success: Whether the operation succeeded
        reason: Reason for failure (if applicable)
        **kwargs: Additional fields to include in log
    """
    log_data = {
        "log_type": "audit",
        "event_category": event_category,
        "success": success,
    }

    if reason is not None:
        log_data["reason"] = reason

    log_data.update(kwargs)

    # Use warning level for failed audit events
    log_level = "info" if success else "warning"
    getattr(logger, log_level)(event, **log_data)


def log_websocket_event(
    event: str,
    connection_id: str,
    **kwargs,
) -> None:
    """Log WebSocket event.

    Args:
        event: Event name (ws_handshake, ws_connected, ws_disconnected, ws_message_received, etc.)
        connection_id: Unique connection identifier
        **kwargs: Additional fields to include in log
    """
    log_data = {
        "log_type": "websocket",
        "connection_id": connection_id,
    }

    log_data.update(kwargs)

    logger.info(event, **log_data)


__all__ = [
    "log_request_event",
    "log_query_event",
    "log_workflow_event",
    "log_audit_event",
    "log_websocket_event",
]

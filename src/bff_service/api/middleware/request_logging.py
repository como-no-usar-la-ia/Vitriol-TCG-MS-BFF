"""ASGI middleware for request/response logging (HTTP + WebSocket).

This middleware provides:
- Automatic request ID generation and tracking
- Request duration measurement
- Structured logging for HTTP requests and WebSocket events
- Context injection (request_id, correlation_id, tenant_id, user_id)

Key features:
- Supports both HTTP and WebSocket connections
- Injects request_id, correlation_id into structlog contextvars
- Calculates request duration
- Must be placed AFTER JWTAuthMiddlewareASGI to get user context

Example:
    app.add_middleware(RequestLoggingMiddleware)
"""

import time
import uuid
from typing import Any

from bff_service.observability.logging_config import (
    log_request_event,
    log_websocket_event,
)
from starlette.datastructures import Headers
from structlog.contextvars import bind_contextvars, unbind_contextvars
from structlog.stdlib import get_logger

logger = get_logger(__name__)

_SENSITIVE_PARAMS = frozenset({"token", "password", "secret", "key", "auth", "api_key"})


def _sanitize_query_string(qs: str) -> str:
    """Reemplaza valores de parámetros sensibles con [REDACTED]."""
    parts = []
    for part in qs.split("&"):
        name, sep, val = part.partition("=")
        parts.append(f"{name}=[REDACTED]" if sep and name.lower() in _SENSITIVE_PARAMS else part)
    return "&".join(parts)


def _sanitize_user_agent(ua: str, max_length: int = 200) -> str:
    """Trunca el User-Agent a una longitud máxima segura."""
    return ua[:max_length]


class RequestLoggingMiddleware:
    """ASGI middleware that logs HTTP requests and WebSocket events.

    Key features:
    - Supports both HTTP and WebSocket connections
    - Injects request_id, correlation_id, tenant_id, user_id into contextvars
    - Calculates request duration
    - Must be placed AFTER JWTAuthMiddlewareASGI to get user context

    Order in middleware chain:
        PrometheusASGIMiddleware -> PayloadSizeMiddleware -> SecurityHeadersMiddleware ->
        CORSMiddleware -> RateLimitMiddleware -> JWTAuthMiddlewareASGI ->
        RequestLoggingMiddleware -> [Routes]
    """

    def __init__(self, app):
        """Initialize middleware.

        Args:
            app: ASGI application
        """
        self.app = app

    async def __call__(self, scope: dict[str, Any], receive, send):
        """Process request and add logging context.

        Args:
            scope: ASGI scope dictionary
            receive: ASGI receive callable
            send: ASGI send callable
        """
        if scope["type"] == "http":
            await self._handle_http(scope, receive, send)
        elif scope["type"] == "websocket":
            await self._handle_websocket(scope, receive, send)
        else:
            # Pass through for other types (lifespan, etc.)
            await self.app(scope, receive, send)

    async def _handle_http(self, scope: dict[str, Any], receive, send):
        """Handle HTTP request with logging.

        Args:
            scope: ASGI scope dictionary
            receive: ASGI receive callable
            send: ASGI send callable
        """
        # Generate request ID
        request_id = str(uuid.uuid4())

        # Extract headers
        headers = Headers(scope=scope)
        correlation_id = headers.get("x-correlation-id", request_id)

        # Extract tenant_id and user_id from headers (set by JWT middleware)
        tenant_id = headers.get("x-tenant-id")
        user_id = headers.get("x-user-id")

        # Bind contextvars for this request
        bind_contextvars(
            request_id=request_id,
            correlation_id=correlation_id,
        )
        if tenant_id:
            bind_contextvars(tenant_id=tenant_id)
        if user_id:
            bind_contextvars(user_id=user_id)

        # Track start time
        start_time = time.perf_counter()

        # Extract client IP
        client_ip = self._get_client_ip(scope)

        # Log request start
        log_request_event(
            event="request_started",
            method=scope["method"],
            path=scope["path"],
            query_string=_sanitize_query_string(scope.get("query_string", b"").decode(errors="ignore")),
            client_ip=client_ip,
            user_agent=_sanitize_user_agent(headers.get("user-agent", "")),
        )

        # Wrap send to capture status code
        status_code = None

        async def logging_send(message):
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = message["status"]
            await send(message)

        try:
            await self.app(scope, receive, logging_send)
        except Exception as e:
            duration_ms = int((time.perf_counter() - start_time) * 1000)
            log_request_event(
                event="request_failed",
                method=scope["method"],
                path=scope["path"],
                status_code=500,
                duration_ms=duration_ms,
                error=str(e),
            )
            raise
        finally:
            duration_ms = int((time.perf_counter() - start_time) * 1000)
            if status_code is not None:
                log_request_event(
                    event="request_completed",
                    method=scope["method"],
                    path=scope["path"],
                    status_code=status_code,
                    duration_ms=duration_ms,
                )

            # Clean up contextvars to prevent bleeding between requests
            unbind_contextvars("request_id", "correlation_id", "tenant_id", "user_id")

    async def _handle_websocket(self, scope: dict[str, Any], receive, send):
        """Handle WebSocket connection with logging.

        Args:
            scope: ASGI scope dictionary
            receive: ASGI receive callable
            send: ASGI send callable
        """
        connection_id = str(uuid.uuid4())
        headers = Headers(scope=scope)
        client_ip = self._get_client_ip(scope)

        # Log handshake
        log_websocket_event(
            event="ws_handshake",
            connection_id=connection_id,
            path=scope["path"],
            client_ip=client_ip,
        )

        # Wrap receive/send for message logging
        async def logging_receive():
            message = await receive()
            # Log received messages
            log_websocket_event(
                event="ws_message_received",
                connection_id=connection_id,
                message_type=message.get("type"),
            )
            return message

        async def logging_send(message):
            # Log sent messages
            log_websocket_event(
                event="ws_message_sent",
                connection_id=connection_id,
                message_type=message.get("type"),
            )
            await send(message)

        try:
            await self.app(scope, logging_receive, logging_send)
            log_websocket_event(
                event="ws_disconnected",
                connection_id=connection_id,
                reason="normal",
            )
        except Exception as e:
            log_websocket_event(
                event="ws_disconnected",
                connection_id=connection_id,
                reason="error",
                error=str(e),
            )
            raise

    def _get_client_ip(self, scope: dict[str, Any]) -> str:
        """Extract client IP from scope, handling proxies.

        Args:
            scope: ASGI scope dictionary

        Returns:
            Client IP address or "unknown"
        """
        headers = Headers(scope=scope)

        # Check for forwarded headers (set by reverse proxy)
        forwarded_for = headers.get("x-forwarded-for")
        if forwarded_for:
            return forwarded_for.split(",")[0].strip()

        real_ip = headers.get("x-real-ip")
        if real_ip:
            return real_ip

        # Fall back to direct client address
        client = scope.get("client")
        if client:
            return client[0]

        return "unknown"


__all__ = ["RequestLoggingMiddleware"]

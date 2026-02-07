"""Payload size limiting middleware for FastAPI.

Provides protection against large payload attacks by enforcing
size limits on request bodies before they are fully processed.

Features:
- Configurable max body size per endpoint
- Early rejection of oversized requests
- Logging of rejected requests for security monitoring
- Support for different limits by HTTP method
"""

from typing import Callable

from fastapi import Request, Response, status
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.types import ASGIApp
from structlog import get_logger

from bff_service.config import get_settings

logger = get_logger(__name__)


class PayloadSizeMiddleware(BaseHTTPMiddleware):
    """Middleware to enforce payload size limits.

    Rejects requests that exceed configured size limits before
    the entire body is read, protecting against memory exhaustion
    attacks.

    Limits can be configured per HTTP method and per path pattern.
    """

    def __init__(
        self,
        app: ASGIApp,
        max_body_size: int | None = None,
        strict_mode: bool = True,
    ) -> None:
        """Initialize payload size middleware.

        Args:
            app: ASGI application
            max_body_size: Maximum body size in bytes (default from settings)
            strict_mode: If True, reject on any size detection error
        """
        super().__init__(app)

        settings = get_settings()

        # Default: 10MB limit
        self._max_body_size = max_body_size or getattr(
            settings, "max_body_size", 10 * 1024 * 1024
        )
        self._strict_mode = strict_mode

        # Per-method limits (multipliers of base limit)
        self._method_multipliers = {
            "GET": 0,  # GET shouldn't have bodies
            "HEAD": 0,
            "OPTIONS": 0,
            "DELETE": 0.1,  # 1MB
            "PATCH": 0.5,  # 5MB
            "PUT": 1.0,  # 10MB
            "POST": 1.0,  # 10MB
        }

        # Per-path patterns (regex -> multiplier)
        self._path_limits = {
            r"/api/v1/batch": 5.0,  # Batch requests: 50MB
            r"/api/v1/ingest": 3.0,  # Card ingest: 30MB
            r"/api/v1/search": 0.1,  # Search: 1MB
            r"/health": 0,
            r"/metrics": 0,
        }

        logger.info(
            "Payload size middleware initialized",
            max_body_size=self._max_body_size,
            strict_mode=strict_mode,
        )

    def _get_limit_for_request(self, request: Request) -> int:
        """Get size limit for specific request.

        Args:
            request: Incoming request

        Returns:
            Maximum allowed body size in bytes
        """
        import re

        # Check method-specific limit
        method = request.method.upper()
        multiplier = self._method_multipliers.get(method, 1.0)

        # Get path from request (handle both url.path and scope["path"])
        path = getattr(request.url, "path", None) or request.scope.get("path", "")

        # Check path-specific limits
        # Path limits override method limits (either higher or lower)
        for pattern, path_multiplier in self._path_limits.items():
            if re.search(pattern, path):
                multiplier = path_multiplier  # Path limits take precedence
                break

        return int(self._max_body_size * multiplier)

    async def dispatch(
        self, request: Request, call_next: Callable
    ) -> Response:
        """Process request with payload size validation.

        Args:
            request: Incoming request
            call_next: Next middleware/route handler

        Returns:
            HTTP response or 413 if payload too large
        """
        # Skip payload size checks for WebSocket connections
        # WebSocket scope has type='websocket'
        if request.scope.get("type") == "websocket":
            return await call_next(request)

        limit = self._get_limit_for_request(request)

        # Zero limit means no body allowed
        if limit == 0:
            # Check Content-Length header
            content_length = request.headers.get("content-length")
            if content_length:
                try:
                    if int(content_length) > 0:
                        logger.warning(
                            "Request rejected: body not allowed for this endpoint",
                            method=request.method,
                            path=request.url.path,
                            content_length=content_length,
                            client_ip=self._get_client_ip(request),
                        )
                        return Response(
                            content='{"error":"invalid_request","message":"Request body not allowed for this endpoint"}',
                            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                            media_type="application/json",
                        )
                except ValueError:
                    if self._strict_mode:
                        return Response(
                            content='{"error":"invalid_request","message":"Invalid Content-Length"}',
                            status_code=status.HTTP_400_BAD_REQUEST,
                            media_type="application/json",
                        )

            return await call_next(request)

        # Check Content-Length header if present
        content_length = request.headers.get("content-length")
        if content_length:
            try:
                size = int(content_length)
                if size > limit:
                    logger.warning(
                        "Request rejected: payload too large (Content-Length)",
                        method=request.method,
                        path=request.url.path,
                        content_length=size,
                        limit=limit,
                        client_ip=self._get_client_ip(request),
                    )
                    return Response(
                        content='{"error":"payload_too_large","message":f"Request body too large. Maximum size is {limit//1024//1024}MB"}',
                        status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                        media_type="application/json",
                    )
            except ValueError:
                if self._strict_mode:
                    return Response(
                        content='{"error":"invalid_request","message":"Invalid Content-Length header"}',
                        status_code=status.HTTP_400_BAD_REQUEST,
                        media_type="application/json",
                    )

        # For chunked requests, we need to check during body processing
        # This is handled by the underlying ASGI server, but we add
        # an additional check by inspecting the request scope
        if hasattr(request, "_body"):
            body_size = len(request._body) if request._body else 0
            if body_size > limit:
                logger.warning(
                    "Request rejected: payload too large (body)",
                    method=request.method,
                    path=request.url.path,
                    body_size=body_size,
                    limit=limit,
                    client_ip=self._get_client_ip(request),
                )
                return Response(
                    content='{"error":"payload_too_large","message":f"Request body too large. Maximum size is {limit//1024//1024}MB"}',
                    status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                    media_type="application/json",
                )

        return await call_next(request)

    def _get_client_ip(self, request: Request) -> str:
        """Get client IP address from request.

        Args:
            request: Incoming request

        Returns:
            Client IP address
        """
        # Check X-Forwarded-For header (for proxied requests)
        forwarded = request.headers.get("X-Forwarded-For")
        if forwarded:
            return forwarded.split(",")[0].strip()

        # Check X-Real-IP header
        real_ip = request.headers.get("X-Real-IP")
        if real_ip:
            return real_ip

        # Fall back to direct client address
        if request.client:
            return request.client.host

        return "unknown"


__all__ = ["PayloadSizeMiddleware"]

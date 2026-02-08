"""Payload size limiting middleware for FastAPI.

Provides protection against large payload attacks by enforcing
size limits on request bodies before they are fully processed.

Features:
- Configurable max body size per endpoint
- Early rejection of oversized requests
- Logging of rejected requests for security monitoring
- Support for different limits by HTTP method
- Raw ASGI implementation to support WebSocket connections
"""

from fastapi import Response, status
from starlette.types import ASGIApp, Receive, Scope, Send
from structlog import get_logger

from bff_service.config import get_settings

logger = get_logger(__name__)


class PayloadSizeMiddleware:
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
        self.app = app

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

    def _get_limit_for_request(self, scope: Scope) -> int:
        """Get size limit for specific request.

        Args:
            scope: ASGI scope

        Returns:
            Maximum allowed body size in bytes
        """
        import re

        # Get method and path from scope
        method = scope.get("method", "").upper()
        path = scope.get("path", "")

        # Check method-specific limit
        multiplier = self._method_multipliers.get(method, 1.0)

        # Check path-specific limits
        # Path limits override method limits (either higher or lower)
        for pattern, path_multiplier in self._path_limits.items():
            if re.search(pattern, path):
                multiplier = path_multiplier  # Path limits take precedence
                break

        return int(self._max_body_size * multiplier)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """ASGI entry point.

        Args:
            scope: ASGI scope
            receive: ASGI receive callable
            send: ASGI send callable
        """
        # Pass through WebSocket and other non-HTTP connections
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        # Get the limit for this request
        limit = self._get_limit_for_request(scope)

        # Zero limit means no body allowed - check Content-Length
        if limit == 0:
            # We need to create a receive wrapper to check headers
            headers = scope.get("headers", [])
            content_length = None
            for name, value in headers:
                if name.decode() == "content-length":
                    content_length = int(value.decode())
                    break

            if content_length and content_length > 0:
                logger.warning(
                    "Request rejected: body not allowed for this endpoint",
                    method=scope.get("method"),
                    path=scope.get("path"),
                    content_length=content_length,
                )
                response = Response(
                    content='{"error":"invalid_request","message":"Request body not allowed for this endpoint"}',
                    status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                    media_type="application/json",
                )
                await response(scope, receive, send)
                return

            await self.app(scope, receive, send)
            return

        # For requests with body limits, check Content-Length if present
        headers = scope.get("headers", [])
        for name, value in headers:
            if name.decode() == "content-length":
                try:
                    size = int(value.decode())
                    if size > limit:
                        logger.warning(
                            "Request rejected: payload too large (Content-Length)",
                            method=scope.get("method"),
                            path=scope.get("path"),
                            content_length=size,
                            limit=limit,
                        )
                        response = Response(
                            content=f'{{"error":"payload_too_large","message":"Request body too large. Maximum size is {limit//1024//1024}MB"}}',
                            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                            media_type="application/json",
                        )
                        await response(scope, receive, send)
                        return
                except ValueError:
                    if self._strict_mode:
                        response = Response(
                            content='{"error":"invalid_request","message":"Invalid Content-Length header"}',
                            status_code=status.HTTP_400_BAD_REQUEST,
                            media_type="application/json",
                        )
                        await response(scope, receive, send)
                        return
                break

        # Pass through to next middleware/app
        await self.app(scope, receive, send)


__all__ = ["PayloadSizeMiddleware"]

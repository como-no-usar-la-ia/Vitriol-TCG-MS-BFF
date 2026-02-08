"""WebSocket-compatible middleware for BFF API Gateway.

This module provides middleware implementations that properly support both
HTTP and WebSocket connections by implementing raw ASGI middleware
instead of using BaseHTTPMiddleware.

The BaseHTTPMiddleware from Starlette has known issues with WebSocket
connections because it wraps the ASGI app and tries to handle everything
as HTTP first, which breaks the WebSocket upgrade handshake.
"""

from typing import Any, Awaitable, Callable

from starlette.datastructures import Headers
from starlette.requests import Request
from starlette.responses import Response
from starlette.types import ASGIApp, Receive, Scope, Send

from bff_service.security.jwt import JWTService, get_jwt_service


class JWTAuthMiddlewareASGI:
    """JWT authentication middleware as a raw ASGI middleware.

    This implementation properly supports both HTTP and WebSocket connections
    by handling both scope types directly.

    For WebSocket connections, the middleware skips authentication and lets
    the WebSocket endpoint handle it (via query parameter token).

    For HTTP requests, it validates JWT tokens from Authorization header
    and adds user context to the request state.

    Usage:
        app = JWTAuthMiddlewareASGI(app, skip_paths=["/health", "/ws"])
    """

    def __init__(
        self,
        app: ASGIApp,
        skip_paths: list[str] | None = None,
    ) -> None:
        """Initialize JWT auth middleware.

        Args:
            app: ASGI application
            skip_paths: List of paths to skip authentication
        """
        self.app = app
        # Default paths to skip
        if skip_paths is None:
            skip_paths = [
                "/health",
                "/metrics",
                "/docs",
                "/redoc",
                "/openapi.json",
                "/api/v1/auth/register",
                "/api/v1/auth/login",
                "/api/v1/auth/refresh",
                "/ws",  # Skip WebSocket - auth handled at endpoint level
                "/ws-test",  # Skip test WebSocket endpoint
            ]

        # Normalize paths (ensure they start with /)
        self.skip_paths = [p if p.startswith("/") else f"/{p}" for p in skip_paths]
        try:
            self._jwt_service = get_jwt_service()
        except Exception as e:
            # If JWT service fails to initialize, log but continue
            # WebSocket endpoints will handle their own auth
            import warnings
            warnings.warn(f"JWT service initialization failed: {e}. WebSocket endpoints will handle their own auth.")
            self._jwt_service = None

    def __getattr__(self, name: str) -> Any:
        """Delegate attribute access to the wrapped app.

        This allows FastAPI to access routes and other attributes.
        """
        return getattr(self.app, name)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """ASGI entry point.

        Args:
            scope: ASGI scope
            receive: ASGI receive callable
            send: ASGI send callable
        """
        # Handle WebSocket connections - pass through directly
        if scope["type"] == "websocket":
            await self.app(scope, receive, send)
            return

        # Handle HTTP requests
        if scope["type"] == "http":
            await self._process_http_request(scope, receive, send)
            return

        # Handle other scope types (lifespan, etc)
        await self.app(scope, receive, send)

    async def _process_http_request(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Process HTTP request with JWT authentication.

        Args:
            scope: ASGI scope
            receive: ASGI receive callable
            send: ASGI send callable
        """
        # Get path from scope
        path = scope.get("path", "")

        # Check if path should be skipped
        if any(path.startswith(skip_path.rstrip("*")) for skip_path in self.skip_paths):
            await self.app(scope, receive, send)
            return

        # Create Request object to access headers
        request = Request(scope, receive)

        # Extract Authorization header
        auth_header = request.headers.get("Authorization")
        if not auth_header or not auth_header.startswith("Bearer "):
            # No auth header - continue without user context
            await self.app(scope, receive, send)
            return

        token = auth_header.removeprefix("Bearer ").strip()
        if not token:
            await self.app(scope, receive, send)
            return

        # Validate token and add user context to scope
        try:
            payload = self._jwt_service.validate_access_token(token)

            # Add user context to scope's state dictionary
            # Request.state reads from scope.get("state", {})
            if "state" not in scope:
                scope["state"] = {}
            scope["state"]["user_id"] = str(payload.user_id)
            scope["state"]["tenant_id"] = str(payload.tenant_id_uuid)
            scope["state"]["email"] = payload.email
            scope["state"]["role"] = payload.role

        except Exception:
            # Invalid token - let route handler deal with it
            pass

        await self.app(scope, receive, send)


__all__ = ["JWTAuthMiddlewareASGI"]

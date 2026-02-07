"""JWT authentication middleware for BFF API Gateway.

This middleware validates JWT tokens and adds user context to request state.
"""

from typing import Awaitable, Callable

from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.types import ASGIApp

from bff_service.security.jwt import JWTService, get_jwt_service


def add_auth_middleware(app: ASGIApp, skip_paths: list[str] | None = None) -> ASGIApp:
    """Add JWT authentication middleware to the application.

    Args:
        app: ASGI application
        skip_paths: List of paths to skip authentication (e.g., ["/health", "/api/v1/auth/login"])

    Returns:
        ASGI application with auth middleware
    """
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
        ]

    # Normalize paths (ensure they start with /)
    skip_paths = [p if p.startswith("/") else f"/{p}" for p in skip_paths]

    async def middleware(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        """Process request through auth middleware.

        Args:
            request: Incoming request
            call_next: Next middleware/handler in chain

        Returns:
            Response with auth headers added
        """
        # Skip authentication for specified paths
        if any(request.url.path.startswith(path.rstrip("*")) for path in skip_paths):
            return await call_next(request)

        # Extract Authorization header
        auth_header = request.headers.get("Authorization")
        if not auth_header or not auth_header.startswith("Bearer "):
            # Let the route handler deal with missing auth (may have custom requirements)
            return await call_next(request)

        token = auth_header.removeprefix("Bearer ").strip()
        if not token:
            return await call_next(request)

        # Validate token
        try:
            jwt_service = get_jwt_service()
            payload = jwt_service.validate_access_token(token)

            # Add user context to request state for downstream use
            # The dependencies will read from request.state
            request.state.user_id = str(payload.user_id)
            request.state.tenant_id = str(payload.tenant_id_uuid)
            request.state.email = payload.email
            request.state.role = payload.role

        except Exception:
            # Invalid token - let route handle it (may return 401)
            pass

        return await call_next(request)

    # Wrap the middleware in a class for proper ASGI integration
    class AuthMiddleware(BaseHTTPMiddleware):
        """JWT authentication middleware class."""

        async def dispatch(self, request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
            """Dispatch request through auth middleware."""
            return await middleware(request, call_next)

    # Create and return middleware instance
    return AuthMiddleware(app)


class JWTAuthMiddleware(BaseHTTPMiddleware):
    """JWT authentication middleware as a class.

    This middleware validates JWT tokens from the Authorization header
    and adds user context to the request state.

    The middleware does NOT reject requests with invalid tokens.
    Instead, it relies on individual route handlers to check for
    authenticated users using the get_current_user dependency.

    This approach allows:
    - Public routes to work without auth
    - Routes with optional auth to work
    - Custom auth error handling per route

    Usage:
        app.add_middleware(JWTAuthMiddleware, skip_paths=["/health", "/api/v1/auth/login"])

    In routes:
        from bff_service.api.dependencies import get_current_user

        @app.get("/api/v1/protected")
        async def protected_route(user: AuthUser = Depends(get_current_user)):
            return {"message": f"Hello {user.email}"}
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
        super().__init__(app)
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
            ]

        # Normalize paths (ensure they start with /)
        self.skip_paths = [p if p.startswith("/") else f"/{p}" for p in skip_paths]
        self._jwt_service = get_jwt_service()

    async def dispatch(
        self,
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        """Process request through auth middleware.

        Args:
            request: Incoming request
            call_next: Next middleware/handler in chain

        Returns:
            Response with auth headers added
        """
        # Skip authentication for WebSocket connections (handled at endpoint level)
        # WebSocket scope has type='websocket'
        if request.scope.get("type") == "websocket":
            return await call_next(request)

        # Skip authentication for specified paths
        path = request.url.path
        if any(path.startswith(skip_path.rstrip("*")) for skip_path in self.skip_paths):
            return await call_next(request)

        # Extract Authorization header
        auth_header = request.headers.get("Authorization")
        if not auth_header or not auth_header.startswith("Bearer "):
            # No auth header - continue without user context
            return await call_next(request)

        token = auth_header.removeprefix("Bearer ").strip()
        if not token:
            return await call_next(request)

        # Validate token and add user context to request state
        try:
            payload = self._jwt_service.validate_access_token(token)

            # Add user context to request state for downstream use
            request.state.user_id = str(payload.user_id)
            request.state.tenant_id = str(payload.tenant_id_uuid)
            request.state.email = payload.email
            request.state.role = payload.role

        except Exception:
            # Invalid token - let route handler deal with it
            # Routes can check for request.state.user_id to verify auth
            pass

        return await call_next(request)

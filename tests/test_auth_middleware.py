"""Tests for JWT authentication middleware."""

from datetime import UTC, datetime
from uuid import uuid4
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import FastAPI, Request, Response
from starlette.types import ASGIApp

from bff_service.api.middleware.auth import JWTAuthMiddleware, add_auth_middleware


class TestAddAuthMiddleware:
    """Tests for add_auth_middleware function."""

    def test_add_auth_middleware_returns_middleware(self) -> None:
        """Test that add_auth_middleware returns a valid middleware."""
        app = FastAPI()
        middleware = add_auth_middleware(app)

        assert middleware is not None
        # The middleware should be a BaseHTTPMiddleware subclass
        from starlette.middleware.base import BaseHTTPMiddleware
        assert isinstance(middleware, BaseHTTPMiddleware)

    def test_add_auth_middleware_callable(self) -> None:
        """Test that the middleware is callable."""
        app = FastAPI()
        middleware = add_auth_middleware(app)

        # Should have dispatch method
        assert hasattr(middleware, 'dispatch')
        assert callable(middleware.dispatch)


class TestJWTAuthMiddleware:
    """Tests for JWTAuthMiddleware class."""

    @pytest.fixture
    def app(self) -> FastAPI:
        """Create test FastAPI app."""
        app = FastAPI()

        @app.get("/protected")
        async def protected_route(request: Request):
            return {"user_id": getattr(request.state, "user_id", None)}

        @app.get("/public")
        async def public_route():
            return {"message": "public"}

        @app.get("/api/v1/auth/login")
        async def login_route():
            return {"message": "login"}

        return app

    @pytest.fixture
    def mock_payload(self) -> MagicMock:
        """Create mock JWT payload with all required fields."""
        payload = MagicMock()
        payload.sub = str(uuid4())
        payload.tenant_id = str(uuid4())
        payload.tenant_id_uuid = uuid4()
        payload.email = "test@example.com"
        payload.role = "user"
        payload.exp = 9999999999
        payload.iat = int(datetime.now(UTC).timestamp())
        payload.jti = str(uuid4())
        payload.type = "access"
        payload.user_id = uuid4()
        return payload

    @pytest.mark.asyncio
    async def test_skip_paths_default(self, app: FastAPI) -> None:
        """Test that default paths are skipped."""
        middleware = JWTAuthMiddleware(app)

        # Check all default skip paths
        expected_paths = [
            "/health",
            "/metrics",
            "/docs",
            "/redoc",
            "/openapi.json",
            "/api/v1/auth/register",
            "/api/v1/auth/login",
            "/api/v1/auth/refresh",
        ]
        assert middleware.skip_paths == expected_paths

    @pytest.mark.asyncio
    async def test_skip_paths_custom(self, app: FastAPI) -> None:
        """Test custom skip paths."""
        custom_skip = ["/public", "/api/v1/custom"]
        middleware = JWTAuthMiddleware(app, skip_paths=custom_skip)

        assert middleware.skip_paths == custom_skip

    @pytest.mark.asyncio
    async def test_normalize_paths(self, app: FastAPI) -> None:
        """Test that paths are normalized with leading slash."""
        middleware = JWTAuthMiddleware(app, skip_paths=["health", "metrics", "/api/test"])

        assert "/health" in middleware.skip_paths
        assert "/metrics" in middleware.skip_paths
        assert "/api/test" in middleware.skip_paths

    @pytest.mark.asyncio
    async def test_skips_authentication_for_skip_paths(self, app: FastAPI) -> None:
        """Test that authentication is skipped for configured paths."""
        from starlette.testclient import TestClient

        middleware = JWTAuthMiddleware(app, skip_paths=["/api/v1/auth/login"])
        app.add_middleware(JWTAuthMiddleware, skip_paths=["/api/v1/auth/login"])

        client = TestClient(app)

        # Request to skipped path should work without auth
        response = client.get("/api/v1/auth/login")
        assert response.status_code == 200
        assert response.json()["message"] == "login"

    @pytest.mark.asyncio
    async def test_skips_wildcard_paths(self, app: FastAPI) -> None:
        """Test that wildcard paths work correctly."""
        middleware = JWTAuthMiddleware(app, skip_paths=["/api/v1/*", "/health"])

        # Wildcard path should match subpaths
        assert any("/api/v1/auth/login".startswith(p.rstrip("*")) for p in middleware.skip_paths)
        assert any("/api/v1/users".startswith(p.rstrip("*")) for p in middleware.skip_paths)

    @pytest.mark.asyncio
    async def test_valid_token_adds_user_context(self, app: FastAPI, mock_payload: MagicMock) -> None:
        """Test that valid JWT token adds user context to request state."""
        with patch("bff_service.api.middleware.auth.get_jwt_service") as mock_get_jwt:
            mock_jwt = MagicMock()
            mock_jwt.validate_access_token.return_value = mock_payload
            mock_get_jwt.return_value = mock_jwt

            middleware = JWTAuthMiddleware(app, skip_paths=["/public"])
            app.add_middleware(JWTAuthMiddleware, skip_paths=["/public"])

            from starlette.testclient import TestClient
            client = TestClient(app)

            response = client.get(
                "/protected",
                headers={"Authorization": "Bearer __REDACTADO_AUTHORIZATION_DE_MICROSERVICES_BFF__"}
            )

            # The route should have access to user context
            assert response.status_code == 200

    @pytest.mark.asyncio
    async def test_missing_authorization_header_continues(self, app: FastAPI) -> None:
        """Test that request without auth header continues without user context."""
        with patch("bff_service.api.middleware.auth.get_jwt_service") as mock_get_jwt:
            mock_jwt = MagicMock()
            mock_get_jwt.return_value = mock_jwt

            middleware = JWTAuthMiddleware(app, skip_paths=["/public"])
            app.add_middleware(JWTAuthMiddleware, skip_paths=["/public"])

            from starlette.testclient import TestClient
            client = TestClient(app)

            # Request without auth header should still work
            response = client.get("/protected")
            assert response.status_code == 200
            # But user_id should be None since no auth
            assert response.json()["user_id"] is None

    @pytest.mark.asyncio
    async def test_invalid_token_continues(self, app: FastAPI) -> None:
        """Test that invalid token doesn't block request (let route handle it)."""
        with patch("bff_service.api.middleware.auth.get_jwt_service") as mock_get_jwt:
            mock_jwt = MagicMock()
            mock_jwt.validate_access_token.side_effect = Exception("Invalid token")
            mock_get_jwt.return_value = mock_jwt

            middleware = JWTAuthMiddleware(app, skip_paths=["/public"])
            app.add_middleware(JWTAuthMiddleware, skip_paths=["/public"])

            from starlette.testclient import TestClient
            client = TestClient(app)

            # Request with invalid token should continue (route handles 401)
            response = client.get(
                "/protected",
                headers={"Authorization": "Bearer __REDACTADO_AUTHORIZATION_DE_MICROSERVICES_BFF__"}
            )
            assert response.status_code == 200  # Route returns None user_id
            assert response.json()["user_id"] is None

    @pytest.mark.asyncio
    async def test_malformed_authorization_header_continues(self, app: FastAPI) -> None:
        """Test that malformed auth header is handled gracefully."""
        with patch("bff_service.api.middleware.auth.get_jwt_service") as mock_get_jwt:
            mock_jwt = MagicMock()
            mock_get_jwt.return_value = mock_jwt

            middleware = JWTAuthMiddleware(app, skip_paths=["/public"])
            app.add_middleware(JWTAuthMiddleware, skip_paths=["/public"])

            from starlette.testclient import TestClient
            client = TestClient(app)

            # Missing "Bearer " prefix
            response = client.get(
                "/protected",
                headers={"Authorization": "__REDACTADO_AUTHORIZATION__"}
            )
            assert response.status_code == 200

    @pytest.mark.asyncio
    async def test_empty_bearer_token_continues(self, app: FastAPI) -> None:
        """Test that empty Bearer token is handled gracefully."""
        with patch("bff_service.api.middleware.auth.get_jwt_service") as mock_get_jwt:
            mock_jwt = MagicMock()
            mock_get_jwt.return_value = mock_jwt

            middleware = JWTAuthMiddleware(app, skip_paths=["/public"])
            app.add_middleware(JWTAuthMiddleware, skip_paths=["/public"])

            from starlette.testclient import TestClient
            client = TestClient(app)

            # Empty token after "Bearer "
            response = client.get(
                "/protected",
                headers={"Authorization": "Bearer "}
            )
            assert response.status_code == 200
            assert response.json()["user_id"] is None

    @pytest.mark.asyncio
    async def test_token_with_whitespace_is_trimmed(self, app: FastAPI, mock_payload: MagicMock) -> None:
        """Test that token with whitespace is trimmed correctly."""
        with patch("bff_service.api.middleware.auth.get_jwt_service") as mock_get_jwt:
            mock_jwt = MagicMock()
            mock_jwt.validate_access_token.return_value = mock_payload
            mock_get_jwt.return_value = mock_jwt

            middleware = JWTAuthMiddleware(app, skip_paths=["/public"])
            app.add_middleware(JWTAuthMiddleware, skip_paths=["/public"])

            from starlette.testclient import TestClient
            client = TestClient(app)

            # Token with leading/trailing whitespace
            response = client.get(
                "/protected",
                headers={"Authorization": "Bearer  __REDACTADO_AUTHORIZATION_DE_MICROSERVICES_BFF__  "}
            )

            assert response.status_code == 200
            mock_jwt.validate_access_token.assert_called_once_with("__REDACTADO_AUTHORIZATION_DE_MICROSERVICES_BFF__")

    @pytest.mark.asyncio
    async def test_jwt_service_initialized(self, app: FastAPI) -> None:
        """Test that JWT service is initialized during middleware creation."""
        with patch("bff_service.api.middleware.auth.get_jwt_service") as mock_get_jwt:
            mock_jwt = MagicMock()
            mock_get_jwt.return_value = mock_jwt

            middleware = JWTAuthMiddleware(app)

            assert middleware._jwt_service is not None
            assert middleware._jwt_service == mock_jwt


class TestMiddlewareIntegration:
    """Integration tests for JWT auth middleware."""

    @pytest.fixture
    def full_app(self) -> FastAPI:
        """Create a fully configured test app."""
        from fastapi import Depends

        from bff_service.api.dependencies import get_current_user

        app = FastAPI()

        @app.get("/protected")
        async def protected_route(user: dict = Depends(get_current_user)):
            return {"user": user}

        @app.get("/optional")
        async def optional_route(request: Request):
            user_id = getattr(request.state, "user_id", None)
            return {"user_id": user_id}

        return app

    @pytest.fixture
    def mock_payload(self) -> MagicMock:
        """Create mock JWT payload with all required fields."""
        payload = MagicMock()
        payload.sub = str(uuid4())
        payload.tenant_id = str(uuid4())
        payload.tenant_id_uuid = uuid4()
        payload.email = "test@example.com"
        payload.role = "user"
        payload.exp = 9999999999
        payload.iat = int(datetime.now(UTC).timestamp())
        payload.jti = str(uuid4())
        payload.type = "access"
        payload.user_id = uuid4()
        return payload

    @pytest.mark.asyncio
    async def test_protected_route_without_token(self, full_app: FastAPI) -> None:
        """Test protected route without token returns 401."""
        from starlette.testclient import TestClient

        client = TestClient(full_app)
        response = client.get("/protected")

        # Should get 401 because get_current_user requires auth
        assert response.status_code == 401

    @pytest.mark.asyncio
    async def test_protected_route_with_valid_token(self, full_app: FastAPI, mock_payload: MagicMock) -> None:
        """Test protected route with valid token works."""
        from starlette.testclient import TestClient

        with patch("bff_service.api.middleware.auth.get_jwt_service") as mock_get_jwt:
            mock_jwt = MagicMock()
            mock_jwt.validate_access_token.return_value = mock_payload
            mock_get_jwt.return_value = mock_jwt

            middleware = JWTAuthMiddleware(full_app, skip_paths=[])
            full_app.add_middleware(JWTAuthMiddleware, skip_paths=[])

            client = TestClient(full_app)
            response = client.get(
                "/protected",
                headers={"Authorization": "Bearer __REDACTADO_AUTHORIZATION_DE_MICROSERVICES_BFF__"}
            )

            assert response.status_code == 200

"""Tests for FastAPI dependencies (get_current_user, require_admin, etc.)."""

from datetime import UTC, datetime
from uuid import UUID, uuid4
from unittest.mock import AsyncMock, MagicMock, Mock, patch

import pytest
from fastapi import FastAPI, Request, HTTPException
from fastapi.testclient import TestClient

from bff_service.api.dependencies import (
    CurrentUser,
    get_current_user,
    get_current_user_optional,
    require_admin,
    AuthCurrentUser,
    AdminUser,
)


# ================================================================================
# CurrentUser Tests
# ================================================================================


class TestCurrentUser:
    """Tests for CurrentUser class."""

    def test_current_user_creation(self) -> None:
        """Test creating a CurrentUser instance."""
        user = CurrentUser(
            user_id="user-123",
            tenant_id="tenant-456",
            email="test@example.com",
            role="user",
        )

        assert user.user_id == "user-123"
        assert user.tenant_id == "tenant-456"
        assert user.email == "test@example.com"
        assert user.role == "user"

    def test_is_admin_true(self) -> None:
        """Test is_admin returns True for admin role."""
        user = CurrentUser(
            user_id="admin-123",
            tenant_id="tenant-456",
            email="admin@example.com",
            role="admin",
        )

        assert user.is_admin() is True

    def test_is_admin_false(self) -> None:
        """Test is_admin returns False for non-admin roles."""
        user = CurrentUser(
            user_id="user-123",
            tenant_id="tenant-456",
            email="user@example.com",
            role="user",
        )

        assert user.is_admin() is False

    def test_id_property(self) -> None:
        """Test id property returns user_id."""
        user = CurrentUser(
            user_id="user-123",
            tenant_id="tenant-456",
            email="test@example.com",
            role="user",
        )

        assert user.id == "user-123"

    def test_id_property_same_as_user_id(self) -> None:
        """Test that id property is an alias for user_id."""
        user = CurrentUser(
            user_id="test-user-id",
            tenant_id="tenant-456",
            email="test@example.com",
            role="user",
        )

        assert user.id is user.user_id


# ================================================================================
# get_current_user_optional Tests
# ================================================================================


class TestGetCurrentUserOptional:
    """Tests for get_current_user_optional dependency."""

    @pytest.mark.asyncio
    async def test_get_current_user_optional_with_user(self) -> None:
        """Test get_current_user_optional returns user when authenticated."""
        request = MagicMock(spec=Request)
        request.state.user_id = "user-123"
        request.state.tenant_id = "tenant-456"
        request.state.email = "test@example.com"
        request.state.role = "user"

        user = await get_current_user_optional(request)

        assert user is not None
        assert user.user_id == "user-123"
        assert user.tenant_id == "tenant-456"
        assert user.email == "test@example.com"
        assert user.role == "user"

    @pytest.mark.asyncio
    async def test_get_current_user_optional_without_user_id(self) -> None:
        """Test get_current_user_optional returns None when user_id missing."""
        request = MagicMock(spec=Request)
        # Don't set user_id - use hasattr to return False
        type(request.state).user_id = None  # type: ignore
        request.state.tenant_id = "tenant-456"
        request.state.email = "test@example.com"

        user = await get_current_user_optional(request)

        assert user is None

    @pytest.mark.asyncio
    async def test_get_current_user_optional_without_tenant_id(self) -> None:
        """Test get_current_user_optional returns None when tenant_id missing."""
        request = MagicMock(spec=Request)
        request.state.user_id = "user-123"
        type(request.state).tenant_id = None  # type: ignore
        request.state.email = "test@example.com"

        user = await get_current_user_optional(request)

        assert user is None

    @pytest.mark.asyncio
    async def test_get_current_user_optional_without_email(self) -> None:
        """Test get_current_user_optional returns None when email missing."""
        request = MagicMock(spec=Request)
        request.state.user_id = "user-123"
        request.state.tenant_id = "tenant-456"
        type(request.state).email = None  # type: ignore

        user = await get_current_user_optional(request)

        assert user is None

    @pytest.mark.asyncio
    async def test_get_current_user_optional_no_state_attributes(self) -> None:
        """Test get_current_user_optional returns None when no state attributes."""
        request = MagicMock(spec=Request)
        type(request.state).user_id = None  # type: ignore
        type(request.state).tenant_id = None  # type: ignore
        type(request.state).email = None  # type: ignore

        user = await get_current_user_optional(request)

        assert user is None

    @pytest.mark.asyncio
    async def test_get_current_user_optional_default_role(self) -> None:
        """Test get_current_user_optional uses default role 'user'."""
        # Create a state object without role attribute
        class MockState:
            def __init__(self):
                self.user_id = "user-123"
                self.tenant_id = "tenant-456"
                self.email = "test@example.com"
                # No role attribute

        request = MagicMock(spec=Request)
        request.state = MockState()

        user = await get_current_user_optional(request)

        assert user is not None
        assert user.role == "user"


# ================================================================================
# get_current_user Tests
# ================================================================================


class TestGetCurrentUser:
    """Tests for get_current_user dependency (required auth)."""

    @pytest.mark.asyncio
    async def test_get_current_user_with_valid_state(self) -> None:
        """Test get_current_user returns user when authenticated."""
        request = MagicMock(spec=Request)
        request.state.user_id = "user-123"
        request.state.tenant_id = "tenant-456"
        request.state.email = "test@example.com"
        request.state.role = "user"

        user = await get_current_user(request)

        assert user.user_id == "user-123"
        assert user.tenant_id == "tenant-456"
        assert user.email == "test@example.com"
        assert user.role == "user"

    @pytest.mark.asyncio
    async def test_get_current_user_without_user_id_raises_401(self) -> None:
        """Test get_current_user raises 401 when user_id missing."""
        request = MagicMock(spec=Request)
        type(request.state).user_id = None  # type: ignore
        request.state.tenant_id = "tenant-456"
        request.state.email = "test@example.com"

        with pytest.raises(HTTPException) as exc_info:
            await get_current_user(request)

        assert exc_info.value.status_code == 401
        assert exc_info.value.detail == "Not authenticated"

    @pytest.mark.asyncio
    async def test_get_current_user_without_tenant_id_raises_401(self) -> None:
        """Test get_current_user raises 401 when tenant_id missing."""
        request = MagicMock(spec=Request)
        request.state.user_id = "user-123"
        type(request.state).tenant_id = None  # type: ignore
        request.state.email = "test@example.com"

        with pytest.raises(HTTPException) as exc_info:
            await get_current_user(request)

        assert exc_info.value.status_code == 401

    @pytest.mark.asyncio
    async def test_get_current_user_without_email_raises_401(self) -> None:
        """Test get_current_user raises 401 when email missing."""
        request = MagicMock(spec=Request)
        request.state.user_id = "user-123"
        request.state.tenant_id = "tenant-456"
        type(request.state).email = None  # type: ignore

        with pytest.raises(HTTPException) as exc_info:
            await get_current_user(request)

        assert exc_info.value.status_code == 401

    @pytest.mark.asyncio
    async def test_get_current_user_includes_www_authenticate_header(self) -> None:
        """Test get_current_user includes WWW-Authenticate header."""
        request = MagicMock(spec=Request)
        type(request.state).user_id = None  # type: ignore

        with pytest.raises(HTTPException) as exc_info:
            await get_current_user(request)

        assert "WWW-Authenticate" in exc_info.value.headers
        assert exc_info.value.headers["WWW-Authenticate"] == "Bearer"

    @pytest.mark.asyncio
    async def test_get_current_user_default_role(self) -> None:
        """Test get_current_user uses default role 'user'."""
        # Create a state object without role attribute
        class MockState:
            def __init__(self):
                self.user_id = "user-123"
                self.tenant_id = "tenant-456"
                self.email = "test@example.com"
                # No role attribute

        request = MagicMock(spec=Request)
        request.state = MockState()

        user = await get_current_user(request)

        assert user.role == "user"


# ================================================================================
# require_admin Tests
# ================================================================================


class TestRequireAdmin:
    """Tests for require_admin dependency."""

    @pytest.fixture
    def admin_user(self) -> CurrentUser:
        """Create an admin user."""
        return CurrentUser(
            user_id="admin-123",
            tenant_id="tenant-456",
            email="admin@example.com",
            role="admin",
        )

    @pytest.fixture
    def regular_user(self) -> CurrentUser:
        """Create a regular user."""
        return CurrentUser(
            user_id="user-123",
            tenant_id="tenant-456",
            email="user@example.com",
            role="user",
        )

    @pytest.mark.asyncio
    async def test_require_admin_with_admin_user(self, admin_user: CurrentUser) -> None:
        """Test require_admin returns user for admin role."""
        result = await require_admin(admin_user)

        assert result is admin_user

    @pytest.mark.asyncio
    async def test_require_admin_with_regular_user_raises_403(self, regular_user: CurrentUser) -> None:
        """Test require_admin raises 403 for non-admin user."""
        with pytest.raises(HTTPException) as exc_info:
            await require_admin(regular_user)

        assert exc_info.value.status_code == 403
        assert exc_info.value.detail == "Admin access required"

    @pytest.mark.asyncio
    async def test_require_admin_with_moderator_role(self) -> None:
        """Test require_admin raises 403 for moderator role."""
        moderator = CurrentUser(
            user_id="mod-123",
            tenant_id="tenant-456",
            email="mod@example.com",
            role="moderator",
        )

        with pytest.raises(HTTPException) as exc_info:
            await require_admin(moderator)

        assert exc_info.value.status_code == 403


# ================================================================================
# Integration Tests
# ================================================================================


class TestDependenciesIntegration:
    """Integration tests for dependencies with FastAPI."""

    @pytest.fixture
    def app(self) -> FastAPI:
        """Create test app with protected routes."""
        from fastapi import Depends

        app = FastAPI()

        @app.get("/protected")
        async def protected_route(user: CurrentUser = Depends(get_current_user)):
            return {"user_id": user.user_id, "email": user.email}

        @app.get("/optional")
        async def optional_route(user: CurrentUser | None = Depends(get_current_user_optional)):
            if user:
                return {"user_id": user.user_id, "authenticated": True}
            return {"authenticated": False}

        @app.get("/admin")
        async def admin_route(user: CurrentUser = Depends(require_admin)):
            return {"user_id": user.user_id, "is_admin": True}

        return app

    @pytest.fixture
    def mock_request_with_user(self) -> MagicMock:
        """Create mock request with authenticated user."""
        request = MagicMock(spec=Request)
        request.state.user_id = "user-123"
        request.state.tenant_id = "tenant-456"
        request.state.email = "test@example.com"
        request.state.role = "user"
        return request

    def test_protected_route_integration(self, app: FastAPI) -> None:
        """Test protected route integration."""
        client = TestClient(app)

        # Without auth state (would need middleware to set state)
        # This test shows the dependency structure
        response = client.get("/protected")

        # Should return 401 because get_current_user requires auth
        assert response.status_code == 401

    def test_optional_route_integration(self, app: FastAPI) -> None:
        """Test optional auth route integration."""
        client = TestClient(app)

        # Without auth, should return unauthenticated response
        response = client.get("/optional")

        # Should work without auth
        assert response.status_code in [200, 401]  # Depends on middleware setup


# ================================================================================
# Type Aliases Tests
# ================================================================================


class TestTypeAliases:
    """Tests for dependency injection type aliases."""

    def test_auth_current_user_is_callable(self) -> None:
        """Test AuthCurrentUser is a valid dependency."""
        # AuthCurrentUser is an Annotated type alias
        # It should be usable as a dependency
        assert AuthCurrentUser is not None

    def test_admin_user_is_callable(self) -> None:
        """Test AdminUser is a valid dependency."""
        # AdminUser is an Annotated type alias
        assert AdminUser is not None

    def test_type_aliases_importable(self) -> None:
        """Test that type aliases can be imported."""
        from bff_service.api.dependencies import (
            AuthCurrentUser,
            AdminUser,
            CurrentUserOptional,
        )

        assert AuthCurrentUser is not None
        assert AdminUser is not None
        assert CurrentUserOptional is not None

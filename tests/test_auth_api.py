"""Tests for authentication API endpoints."""

import asyncio
import os
from collections.abc import AsyncGenerator, Generator
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import pytest_asyncio
from fastapi.testclient import TestClient
from httpx import AsyncClient
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker

# Set testing flag before imports to control database initialization
os.environ["TESTING"] = "false"  # Auth tests need real database

# Test database URL (use separate test database)
TEST_DATABASE_URL = "postgresql+asyncpg://__REDACTADO_URL_CON_CREDENCIAL_DE_MICROSERVICES_SEAR__@localhost:5432/mtcg_test"

# Import after setting env var
from bff_service.db.models import Base, AuthAuditLog, AuthOneTimeToken, AuthRefreshToken, AuthUser
from bff_service.db.models import TokenType as OTTokenType


# ================================================================================
# Database session-scoped fixtures
# ================================================================================

@pytest_asyncio.fixture(scope="session")
async def setup_test_database():
    """Set up test database tables once per session.

    Note: Schema is managed by Alembic migrations, not by tests.
    We only verify tables exist and clean up data between tests.
    """
    engine = create_async_engine(
        TEST_DATABASE_URL,
        echo=False,
        pool_pre_ping=True,
    )

    # Schema is managed by Alembic - just verify connection works
    async with engine.begin() as conn:
        # Verify auth_user table exists (managed by Alembic)
        await conn.execute(text("SELECT 1 FROM auth_user LIMIT 1"))

    yield

    # Don't drop tables - schema is managed by Alembic
    await engine.dispose()


@pytest_asyncio.fixture(scope="function")
async def db_session(setup_test_database) -> AsyncGenerator[AsyncSession, None]:
    """Create a fresh database session for each test."""
    # Create engine for this test
    engine = create_async_engine(
        TEST_DATABASE_URL,
        echo=False,
        pool_pre_ping=True,
        pool_size=5,
        max_overflow=10,
    )

    # Create session maker
    async_session_maker_instance = async_sessionmaker(
        engine,
        class_=AsyncSession,
        expire_on_commit=False,
    )

    async with async_session_maker_instance() as session:
        # Clean up before test (orden inverso a FK deps)
        await session.execute(AuthAuditLog.__table__.delete())
        await session.execute(AuthOneTimeToken.__table__.delete())
        await session.execute(AuthRefreshToken.__table__.delete())
        await session.execute(AuthUser.__table__.delete())
        await session.commit()
        yield session

    await engine.dispose()


# ================================================================================
# App fixture with database integration
# ================================================================================

@pytest_asyncio.fixture(scope="function")
async def test_app(db_session: AsyncSession):
    """Create test app with database integration."""
    from bff_service import config as config_module
    from bff_service.db import session as db_session

    # Clear settings cache
    config_module.get_settings.cache_clear()

    # Store original state
    original_engine = db_session._engine
    original_session_maker = db_session._async_session_maker

    # Create a session maker function that returns our session
    async def get_test_session_maker():
        async def maker():
            return db_session
        return maker

    # Set test database URL
    os.environ["BFF_DATABASE_URL"] = TEST_DATABASE_URL

    try:
        # Clear module state
        db_session._engine = None
        db_session._async_session_maker = None

        # Create the app - it will use our patched session maker
        from bff_service.main import create_app
        app = create_app()
        yield app
    finally:
        # Restore original state
        db_session._engine = original_engine
        db_session._async_session_maker = original_session_maker
        config_module.get_settings.cache_clear()


@pytest_asyncio.fixture(scope="function")
async def test_app_no_rate_limit(db_session: AsyncSession):
    """Create test app with database integration and rate limiting DISABLED."""
    from bff_service import config as config_module
    from bff_service.db import session as db_session

    # Clear settings cache
    config_module.get_settings.cache_clear()

    # Store original state
    original_engine = db_session._engine
    original_session_maker = db_session._async_session_maker

    # Create a session maker function that returns our session
    async def get_test_session_maker():
        async def maker():
            return db_session
        return maker

    # Set test database URL and DISABLE rate limiting
    os.environ["BFF_DATABASE_URL"] = TEST_DATABASE_URL
    os.environ["BFF_RATE_LIMIT_ENABLED"] = "false"

    try:
        # Clear module state
        db_session._engine = None
        db_session._async_session_maker = None

        # Create the app - it will use our patched session maker
        from bff_service.main import create_app
        app = create_app()
        yield app
    finally:
        # Restore original state
        db_session._engine = original_engine
        db_session._async_session_maker = original_session_maker
        config_module.get_settings.cache_clear()


@pytest.fixture(scope="function")
def client_no_rate_limit(test_app_no_rate_limit) -> Generator[TestClient, None, None]:
    """Create test client with rate limiting DISABLED."""
    with TestClient(test_app_no_rate_limit) as tc:
        yield tc


@pytest.fixture(scope="function")
def client(test_app) -> Generator[TestClient, None, None]:
    """Create test client."""
    with TestClient(test_app) as tc:
        yield tc


@pytest_asyncio.fixture(scope="function")
async def async_client(test_app) -> AsyncGenerator[AsyncClient, None]:
    """Create async test client."""
    from httpx import ASGITransport
    async with AsyncClient(transport=ASGITransport(app=test_app), base_url="http://test") as ac:
        yield ac


# ================================================================================
# Helper fixtures
# ================================================================================


@pytest.fixture
def test_user_data():
    """Sample user registration data with unique email."""
    import time
    timestamp = int(time.time() * 1000)
    return {
        "email": f"test-{timestamp}@example.com",
        "password": "__REDACTADO_PASSWORD__",  # Strong password: mixed case, digit, special char, no patterns
        "full_name": "Test User",
    }


@pytest_asyncio.fixture
async def create_test_user(db_session: AsyncSession, test_user_data):
    """Factory fixture to create a test user in the database."""

    async def _create_user(
        email: str = test_user_data["email"],
        password: str = test_user_data["password"],
        full_name: str = test_user_data["full_name"],
        is_active: bool = True,
        role: str = "user",
    ) -> AuthUser:
        from bff_service.security.password import PasswordService

        password_service = PasswordService()
        user = AuthUser(
            email=email,
            password_hash=password_service.hash(password),
            full_name=full_name,
            is_active=is_active,
            role=role,
        )
        db_session.add(user)
        await db_session.flush()
        return user

    return _create_user


@pytest_asyncio.fixture
async def authenticated_user(create_test_user):
    """Create and authenticate a test user, returning tokens."""

    async def _auth_user(
        email: str = "auth@example.com",
        password: str = "__REDACTADO_PASSWORD__",  # Strong password
        full_name: str = "Auth User",
    ) -> tuple[AuthUser, dict]:
        from bff_service.security.jwt import JWTService

        # Create user
        user = await create_test_user(
            email=email,
            password=password,
            full_name=full_name,
        )

        # Create tokens
        jwt_service = JWTService()
        token_pair = jwt_service.create_token_pair(
            user_id=user.user_id,
            tenant_id=user.tenant_id,
            email=user.email,
            role=user.role,
        )

        return user, token_pair.model_dump()

    return _auth_user


# ================================================================================
# Cleanup fixture
# ================================================================================


@pytest_asyncio.fixture(autouse=True)
async def cleanup_asyncio_tasks():
    """Ensure all async tasks are cleaned up after each test."""
    before_tasks = set(asyncio.all_tasks())
    yield

    current_task = asyncio.current_task()
    all_tasks = asyncio.all_tasks()
    new_tasks = [t for t in all_tasks if t != current_task and t not in before_tasks]

    if new_tasks:
        for task in new_tasks:
            task.cancel()

        try:
            await asyncio.wait_for(
                asyncio.gather(*new_tasks, return_exceptions=True),
                timeout=5.0,
            )
        except asyncio.TimeoutError:
            pass


# ================================================================================
# Tests: Registration
# ================================================================================


def test_register_success(client: TestClient, test_user_data):
    """Test successful user registration."""
    response = client.post("/api/v1/auth/register", json=test_user_data)

    assert response.status_code == 201

    data = response.json()
    assert "id" in data
    assert "user_id" in data
    assert "tenant_id" in data
    assert data["email"] == test_user_data["email"]
    assert data["full_name"] == test_user_data["full_name"]
    assert data["role"] == "user"
    assert data["is_active"] is True
    assert data["is_verified"] is False
    assert "created_at" in data


def test_register_duplicate_email(client: TestClient, test_user_data):
    """Test registration with duplicate email fails."""
    # First registration
    response1 = client.post("/api/v1/auth/register", json=test_user_data)
    assert response1.status_code == 201

    # Second registration with same email — ahora devuelve 409 (no enumera el email)
    response2 = client.post("/api/v1/auth/register", json=test_user_data)
    assert response2.status_code == 409

    data = response2.json()
    assert "error" in data or "detail" in data


def test_register_weak_password(client: TestClient):
    """Test registration with __REDACTADO_PASSWORD__ password fails."""
    weak_passwords = [
        {"email": "test1@example.com", "password": "__REDACTADO_PASSWORD__"},  # Too __REDACTADO_INTERNAL_API_SECRET__
        {"email": "test2@example.com", "password": "__REDACTADO_PASSWORD__"},  # No uppercase
        {"email": "test3@example.com", "password": "__REDACTADO_PASSWORD__"},  # No __REDACTADO_PASSWORDS__
        {"email": "test4@example.com", "password": "__REDACTADO_PASSWORD__"},  # No digits
    ]

    for data in weak_passwords:
        response = client.post("/api/v1/auth/register", json=data)
        assert response.status_code == 422  # Validation error


def test_register_invalid_email(client: TestClient):
    """Test registration with invalid email fails."""
    data = {
        "email": "not-an-email",
        "password": "__REDACTADO_PASSWORD__",  # Strong password
    }
    response = client.post("/api/v1/auth/register", json=data)
    assert response.status_code == 422


# ================================================================================
# Tests: Login
# ================================================================================


def test_login_success(client: TestClient, test_user_data):
    """Test successful login."""
    # Register user first
    client.post("/api/v1/auth/register", json=test_user_data)

    # Login
    login_data = {
        "email": test_user_data["email"],
        "password": test_user_data["password"],
    }
    response = client.post("/api/v1/auth/login", json=login_data)

    assert response.status_code == 200

    data = response.json()
    assert "access_token" in data
    assert "refresh_token" in data
    assert data["token_type"] == "bearer"
    assert "expires_in" in data
    assert isinstance(data["expires_in"], int)


def test_login_invalid_email(client: TestClient):
    """Test login with invalid email fails."""
    login_data = {
        "email": "nonexistent@example.com",
        "password": "__REDACTADO_PASSWORD__",
    }
    response = client.post("/api/v1/auth/login", json=login_data)

    assert response.status_code == 401


def test_login_invalid_password(client: TestClient, test_user_data):
    """Test login with invalid password fails."""
    # Register user first
    client.post("/api/v1/auth/register", json=test_user_data)

    # Login with wrong password
    login_data = {
        "email": test_user_data["email"],
        "password": "__REDACTADO_PASSWORD__",
    }
    response = client.post("/api/v1/auth/login", json=login_data)

    assert response.status_code == 401


@pytest.mark.asyncio
async def test_login_inactive_user(db_session: AsyncSession, test_user_data, test_app):
    """Test login with inactive user fails."""
    from bff_service.security.password import PasswordService

    # Create inactive user directly in DB
    password_service = PasswordService()
    user = AuthUser(
        email=test_user_data["email"],
        password_hash=password_service.hash(test_user_data["password"]),
        full_name=test_user_data["full_name"],
        is_active=False,
    )
    db_session.add(user)
    await db_session.commit()

    # Use the test app to try login
    with TestClient(test_app) as client:
        login_data = {
            "email": test_user_data["email"],
            "password": test_user_data["password"],
        }
        response = client.post("/api/v1/auth/login", json=login_data)

        assert response.status_code == 401


# ================================================================================
# Tests: Token Refresh
# ================================================================================


def test_refresh_token_success(client: TestClient, test_user_data):
    """Test successful token refresh."""
    # Register and login
    client.post("/api/v1/auth/register", json=test_user_data)

    login_data = {
        "email": test_user_data["email"],
        "password": test_user_data["password"],
    }
    login_response = client.post("/api/v1/auth/login", json=login_data)
    tokens = login_response.json()

    # Refresh token
    refresh_data = {
        "refresh_token": tokens["refresh_token"],
    }
    response = client.post("/api/v1/auth/refresh", json=refresh_data)

    assert response.status_code == 200

    data = response.json()
    assert "access_token" in data
    assert "refresh_token" in data
    # New tokens should be different
    assert data["access_token"] != tokens["access_token"]
    assert data["refresh_token"] != tokens["refresh_token"]


def test_refresh_token_invalid(client: TestClient):
    """Test refresh with invalid token fails."""
    refresh_data = {
        "refresh_token": "__REDACTADO_AUTHORIZATION_DE_MICROSERVICES_BFF__",
    }
    response = client.post("/api/v1/auth/refresh", json=refresh_data)

    assert response.status_code == 401


# ================================================================================
# Tests: Logout
# ================================================================================


def test_logout_success(client: TestClient, test_user_data):
    """Test successful logout."""
    # Register and login
    client.post("/api/v1/auth/register", json=test_user_data)

    login_data = {
        "email": test_user_data["email"],
        "password": test_user_data["password"],
    }
    login_response = client.post("/api/v1/auth/login", json=login_data)
    tokens = login_response.json()

    # Logout
    logout_data = {
        "refresh_token": tokens["refresh_token"],
    }
    response = client.post("/api/v1/auth/logout", json=logout_data)

    assert response.status_code == 204

    # Try to use the refresh token again
    refresh_data = {
        "refresh_token": tokens["refresh_token"],
    }
    response2 = client.post("/api/v1/auth/refresh", json=refresh_data)

    assert response2.status_code == 401


# ================================================================================
# Tests: Get Current User
# ================================================================================


def test_get_me_success(client: TestClient, test_user_data):
    """Test getting current user info."""
    # Register and login
    client.post("/api/v1/auth/register", json=test_user_data)

    login_data = {
        "email": test_user_data["email"],
        "password": test_user_data["password"],
    }
    login_response = client.post("/api/v1/auth/login", json=login_data)
    tokens = login_response.json()

    # Get current user
    headers = {"Authorization": f"Bearer {tokens['access_token']}"}
    response = client.get("/api/v1/auth/me", headers=headers)

    assert response.status_code == 200

    data = response.json()
    assert data["email"] == test_user_data["email"]
    assert data["full_name"] == test_user_data["full_name"]
    assert data["is_active"] is True


def test_get_me_unauthorized(client: TestClient):
    """Test getting current user without auth fails."""
    response = client.get("/api/v1/auth/me")
    assert response.status_code == 401


def test_get_me_invalid_token(client: TestClient):
    """Test getting current user with invalid token fails."""
    headers = {"Authorization": "Bearer __REDACTADO_AUTHORIZATION_DE_MICROSERVICES_BFF__"}
    response = client.get("/api/v1/auth/me", headers=headers)
    assert response.status_code == 401


# ================================================================================
# Tests: Change Password
# ================================================================================


def test_change_password_success(client_no_rate_limit: TestClient, test_user_data):
    """Test successful password change."""
    # Mock the auth rate limiter to avoid rate limiting in this test
    from bff_service.security.auth_rate_limit import set_auth_rate_limiter
    from unittest.mock import MagicMock

    # Create a mock rate limiter that always allows requests
    mock_rate_limiter = MagicMock()
    mock_rate_limiter.check_rate_limit.return_value = (True, None)  # (allowed, error)

    # Set the mock rate limiter
    original_rate_limiter = set_auth_rate_limiter(mock_rate_limiter)

    try:
        # Register and login
        client_no_rate_limit.post("/api/v1/auth/register", json=test_user_data)

        login_data = {
            "email": test_user_data["email"],
            "password": test_user_data["password"],
        }
        login_response = client_no_rate_limit.post("/api/v1/auth/login", json=login_data)
        tokens = login_response.json()

        # Change password
        password_data = {
            "current_password": test_user_data["password"],
            "new_password": "__REDACTADO_NEW_PASSWORD__",  # Strong password
        }
        headers = {"Authorization": f"Bearer {tokens['access_token']}"}
        response = client_no_rate_limit.post("/api/v1/auth/change-password", json=password_data, headers=headers)

        assert response.status_code == 204

        # Login with old password should fail
        login_response2 = client_no_rate_limit.post("/api/v1/auth/login", json=login_data)
        assert login_response2.status_code == 401

        # Login with new password should succeed
        login_data_new = {
            "email": test_user_data["email"],
            "password": "__REDACTADO_NEW_PASSWORD__",  # Strong password
        }
        login_response3 = client_no_rate_limit.post("/api/v1/auth/login", json=login_data_new)
        assert login_response3.status_code == 200
    finally:
        # Restore original rate limiter
        from bff_service.security.auth_rate_limit import _auth_rate_limiter
        global _auth_rate_limiter
        _auth_rate_limiter = original_rate_limiter


def test_change_password_wrong_current(client: TestClient, test_user_data):
    """Test changing password with wrong current password fails."""
    # Register and login
    client.post("/api/v1/auth/register", json=test_user_data)

    login_data = {
        "email": test_user_data["email"],
        "password": test_user_data["password"],
    }
    login_response = client.post("/api/v1/auth/login", json=login_data)
    tokens = login_response.json()

    # Try to change with wrong current password
    password_data = {
        "current_password": "__REDACTADO_PASSWORD__",
        "new_password": "__REDACTADO_NEW_PASSWORD__",  # Strong password
    }
    headers = {"Authorization": f"Bearer {tokens['access_token']}"}
    response = client.post("/api/v1/auth/change-password", json=password_data, headers=headers)

    assert response.status_code == 400


def test_change_password_weak_new(client: TestClient, test_user_data):
    """Test changing password to __REDACTADO_PASSWORD__ password fails."""
    # Register and login
    client.post("/api/v1/auth/register", json=test_user_data)

    login_data = {
        "email": test_user_data["email"],
        "password": test_user_data["password"],
    }
    login_response = client.post("/api/v1/auth/login", json=login_data)
    tokens = login_response.json()

    # Try to change to __REDACTADO_PASSWORD__ password
    password_data = {
        "current_password": test_user_data["password"],
        "new_password": "__REDACTADO_PASSWORD__",
    }
    headers = {"Authorization": f"Bearer {tokens['access_token']}"}
    response = client.post("/api/v1/auth/change-password", json=password_data, headers=headers)

    assert response.status_code == 422


# ================================================================================
# Tests: Device Sessions
# ================================================================================


def test_list_devices_returns_active_sessions(client: TestClient, test_user_data):
    """Test que GET /devices retorna las sesiones activas después del login."""
    client.post("/api/v1/auth/register", json=test_user_data)

    login_data = {"email": test_user_data["email"], "password": test_user_data["password"]}
    tokens = client.post("/api/v1/auth/login", json=login_data).json()

    headers = {"Authorization": f"Bearer {tokens['access_token']}"}
    response = client.get("/api/v1/auth/devices", headers=headers)

    assert response.status_code == 200
    data = response.json()
    assert isinstance(data, list)
    assert len(data) >= 1
    assert "id" in data[0]
    assert "created_at" in data[0]


def test_list_devices_excludes_revoked(client: TestClient, test_user_data):
    """Test que las sesiones revocadas no aparecen en la lista."""
    client.post("/api/v1/auth/register", json=test_user_data)

    login_data = {"email": test_user_data["email"], "password": test_user_data["password"]}
    tokens = client.post("/api/v1/auth/login", json=login_data).json()

    # Logout revoca el refresh token
    client.post("/api/v1/auth/logout", json={"refresh_token": tokens["refresh_token"]})

    # Nuevo login → nueva sesión activa
    tokens2 = client.post("/api/v1/auth/login", json=login_data).json()

    headers = {"Authorization": f"Bearer {tokens2['access_token']}"}
    response = client.get("/api/v1/auth/devices", headers=headers)

    assert response.status_code == 200
    data = response.json()
    # Solo la sesión nueva debe estar activa
    assert len(data) == 1


def test_list_devices_unauthorized(client: TestClient):
    """Test que GET /devices sin auth retorna 401."""
    response = client.get("/api/v1/auth/devices")
    assert response.status_code == 401


def test_revoke_device_success(client: TestClient, test_user_data):
    """Test que DELETE /devices/{id} revoca la sesión correctamente."""
    client.post("/api/v1/auth/register", json=test_user_data)

    login_data = {"email": test_user_data["email"], "password": test_user_data["password"]}
    tokens = client.post("/api/v1/auth/login", json=login_data).json()

    headers = {"Authorization": f"Bearer {tokens['access_token']}"}

    # Obtener ID de la sesión
    devices = client.get("/api/v1/auth/devices", headers=headers).json()
    device_id = devices[0]["id"]

    # Revocar
    response = client.delete(f"/api/v1/auth/devices/{device_id}", headers=headers)
    assert response.status_code == 204

    # La sesión ya no debe aparecer en la lista
    devices_after = client.get("/api/v1/auth/devices", headers=headers).json()
    assert len(devices_after) == 0


def test_revoke_device_not_found(client: TestClient, test_user_data):
    """Test que DELETE /devices/{id} con ID inexistente retorna 404."""
    import uuid

    client.post("/api/v1/auth/register", json=test_user_data)

    login_data = {"email": test_user_data["email"], "password": test_user_data["password"]}
    tokens = client.post("/api/v1/auth/login", json=login_data).json()

    headers = {"Authorization": f"Bearer {tokens['access_token']}"}
    response = client.delete(f"/api/v1/auth/devices/{uuid.uuid4()}", headers=headers)
    assert response.status_code == 404


def test_revoke_device_wrong_user(client: TestClient, test_user_data):
    """Test que DELETE /devices/{id} con sesión de otro usuario retorna 404."""
    import time

    # Usuario A
    client.post("/api/v1/auth/register", json=test_user_data)
    tokens_a = client.post(
        "/api/v1/auth/login",
        json={"email": test_user_data["email"], "password": test_user_data["password"]},
    ).json()

    # Usuario B
    ts = int(time.time() * 1000)
    user_b = {"email": f"userb-{ts}@example.com", "password": "__REDACTADO_PASSWORD__", "full_name": "User B"}
    client.post("/api/v1/auth/register", json=user_b)
    tokens_b = client.post(
        "/api/v1/auth/login",
        json={"email": user_b["email"], "password": user_b["password"]},
    ).json()

    # Obtener sesión de B
    headers_b = {"Authorization": f"Bearer {tokens_b['access_token']}"}
    devices_b = client.get("/api/v1/auth/devices", headers=headers_b).json()
    device_b_id = devices_b[0]["id"]

    # A intenta revocar sesión de B → 404 (no revela que existe)
    headers_a = {"Authorization": f"Bearer {tokens_a['access_token']}"}
    response = client.delete(f"/api/v1/auth/devices/{device_b_id}", headers=headers_a)
    assert response.status_code == 404


# ================================================================================
# Forgot Password
# ================================================================================


def test_forgot_password_returns_202_always(client: TestClient):
    """Siempre retorna 202 para no revelar si el email existe."""
    with patch("bff_service.api.routes.auth.get_email_service") as mock_factory:
        response = client.post(
            "/api/v1/auth/forgot-password",
            json={"email": "ghost@example.com"},
        )
    assert response.status_code == 202
    mock_factory.assert_not_called()


def test_forgot_password_sends_email_for_existing_user(client: TestClient, test_user_data):
    """Envía email cuando el usuario existe."""
    client.post("/api/v1/auth/register", json=test_user_data)

    mock_service = MagicMock()
    mock_service.send_password_reset = AsyncMock()
    with patch("bff_service.api.routes.auth.get_email_service", return_value=mock_service):
        response = client.post(
            "/api/v1/auth/forgot-password",
            json={"email": test_user_data["email"]},
        )

    assert response.status_code == 202
    mock_service.send_password_reset.assert_called_once()


# ================================================================================
# Reset Password
# ================================================================================


def test_reset_password_invalid_token(client: TestClient):
    """Token inválido → 400."""
    response = client.post(
        "/api/v1/auth/reset-password",
        json={"token": "totally-invalid-token-xyz", "new_password": "__REDACTADO_NEW_PASSWORD__!"},
    )
    assert response.status_code == 400


def test_reset_password_success(client: TestClient, test_user_data):
    """Token válido → 204, contraseña cambiada."""
    client.post("/api/v1/auth/register", json=test_user_data)

    captured_token: list[str] = []

    async def _capture(to_email: str, token: str) -> None:
        captured_token.append(token)

    mock_service = MagicMock()
    mock_service.send_password_reset = AsyncMock(side_effect=_capture)
    with patch("bff_service.api.routes.auth.get_email_service", return_value=mock_service):
        client.post(
            "/api/v1/auth/forgot-password",
            json={"email": test_user_data["email"]},
        )

    assert len(captured_token) == 1

    new_password = "__REDACTADO_NEW_PASSWORD__!"
    response = client.post(
        "/api/v1/auth/reset-password",
        json={"token": captured_token[0], "new_password": new_password},
    )
    assert response.status_code == 204

    # Contraseña vieja ya no funciona
    old_login = client.post(
        "/api/v1/auth/login",
        json={"email": test_user_data["email"], "password": test_user_data["password"]},
    )
    assert old_login.status_code == 401

    # Contraseña nueva funciona
    new_login = client.post(
        "/api/v1/auth/login",
        json={"email": test_user_data["email"], "password": new_password},
    )
    assert new_login.status_code == 200


@pytest.mark.asyncio
async def test_reset_password_expired_token(async_client: AsyncClient, db_session):
    """Token expirado → 400."""
    import secrets

    from bff_service.security.jwt import JWTService as _JWT

    user_data = {
        "email": "expired-reset@example.com",
        "password": "__REDACTADO_PASSWORD__",
        "full_name": "Test Expired",
    }

    mock_service = MagicMock()
    mock_service.send_email_verification = AsyncMock()
    with patch("bff_service.api.routes.auth.get_email_service", return_value=mock_service):
        reg = await async_client.post("/api/v1/auth/register", json=user_data)
    assert reg.status_code == 201

    result = await db_session.execute(
        select(AuthUser).where(AuthUser.email == user_data["email"])
    )
    user = result.scalar_one()

    # Crear OTT con expires_at en el pasado
    token = secrets.token_urlsafe(32)
    ott = AuthOneTimeToken(
        user_id=user.id,
        token_hash=_JWT().hash_token(token),
        token_type=OTTokenType.PASSWORD_RESET,
        expires_at=datetime.now(UTC) - timedelta(hours=1),
    )
    db_session.add(ott)
    await db_session.commit()

    response = await async_client.post(
        "/api/v1/auth/reset-password",
        json={"token": token, "new_password": "__REDACTADO_NEW_PASSWORD__!"},
    )
    assert response.status_code == 400


# ================================================================================
# Verify Email
# ================================================================================


def test_verify_email_invalid_token(client: TestClient):
    """Token inválido → 400."""
    response = client.post(
        "/api/v1/auth/verify-email",
        json={"token": "invalid-token-xyz"},
    )
    assert response.status_code == 400


def test_verify_email_success(client: TestClient, test_user_data):
    """Token válido → 204, usuario queda verificado."""
    captured_token: list[str] = []

    async def _capture(to_email: str, token: str) -> None:
        captured_token.append(token)

    mock_service = MagicMock()
    mock_service.send_email_verification = AsyncMock(side_effect=_capture)
    with patch("bff_service.api.routes.auth.get_email_service", return_value=mock_service):
        client.post("/api/v1/auth/register", json=test_user_data)

    assert len(captured_token) == 1

    response = client.post(
        "/api/v1/auth/verify-email",
        json={"token": captured_token[0]},
    )
    assert response.status_code == 204

    # El usuario ya aparece como verificado
    tokens = client.post(
        "/api/v1/auth/login",
        json={"email": test_user_data["email"], "password": test_user_data["password"]},
    ).json()
    me = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {tokens['access_token']}"},
    ).json()
    assert me["is_verified"] is True


# ================================================================================
# Resend Verification
# ================================================================================


def test_resend_verification_returns_202_always(client: TestClient):
    """Siempre retorna 202 para no revelar si el email existe."""
    with patch("bff_service.api.routes.auth.get_email_service") as mock_factory:
        response = client.post(
            "/api/v1/auth/resend-verification",
            json={"email": "ghost@example.com"},
        )
    assert response.status_code == 202
    mock_factory.assert_not_called()


def test_resend_verification_sends_email_for_unverified_user(client: TestClient, test_user_data):
    """Envía email para usuario no verificado."""
    # Registrar sin verificar (silenciar el email de registro)
    mock_silent = MagicMock()
    mock_silent.send_email_verification = AsyncMock()
    with patch("bff_service.api.routes.auth.get_email_service", return_value=mock_silent):
        client.post("/api/v1/auth/register", json=test_user_data)

    # Re-enviar verificación
    mock_resend = MagicMock()
    mock_resend.send_email_verification = AsyncMock()
    with patch("bff_service.api.routes.auth.get_email_service", return_value=mock_resend):
        response = client.post(
            "/api/v1/auth/resend-verification",
            json={"email": test_user_data["email"]},
        )

    assert response.status_code == 202
    mock_resend.send_email_verification.assert_called_once()


# ================================================================================
# Register — envío de email de verificación
# ================================================================================


def test_register_sends_verification_email(client: TestClient, test_user_data):
    """El registro envía email de verificación (fire-and-forget)."""
    mock_service = MagicMock()
    mock_service.send_email_verification = AsyncMock()
    with patch("bff_service.api.routes.auth.get_email_service", return_value=mock_service):
        response = client.post("/api/v1/auth/register", json=test_user_data)

    assert response.status_code == 201
    mock_service.send_email_verification.assert_called_once()
    call_kwargs = mock_service.send_email_verification.call_args
    assert call_kwargs.kwargs["to_email"] == test_user_data["email"]

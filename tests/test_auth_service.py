"""Tests for AuthService business logic."""

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest
from sqlalchemy import exc as sqlalchemy_exc

from bff_service.db.models import AuthUser
from bff_service.security.jwt import TokenPair
from bff_service.services.auth_service import (
    AuditEvent,
    AuthService,
    InvalidCredentialsError,
    InvalidTokenError,
    UserAlreadyExistsError,
    UserInactiveError,
)


@pytest.fixture
def mock_session():
    """Create a properly mocked database session."""
    session = MagicMock()
    session.add = MagicMock()
    session.flush = AsyncMock()
    session.commit = AsyncMock()
    session.rollback = AsyncMock()
    session.refresh = AsyncMock()
    session.expunge = MagicMock()

    # Mock execute to return a result with scalar_one_or_none
    mock_result = MagicMock()
    mock_result.scalar_one_or_none = MagicMock(return_value=None)
    mock_result.first = MagicMock(return_value=None)
    mock_result.scalars = MagicMock(return_value=MagicMock(all=MagicMock(return_value=[])))

    session.execute = AsyncMock(return_value=mock_result)
    return session


class TestAuthServiceInit:
    """Tests for AuthService initialization."""

    def test_init(self, mock_session) -> None:
        """Test AuthService initialization."""
        with patch("bff_service.services.auth_service.JWTService"), \
             patch("bff_service.services.auth_service.PasswordService"), \
             patch("bff_service.services.auth_service.get_settings"):
            service = AuthService(session=mock_session)

        assert service._session is mock_session
        assert service._jwt is not None
        assert service._password is not None
        assert service._settings is not None


class TestRegisterUser:
    """Tests for register_user method."""

    @pytest.fixture
    def service(self, mock_session) -> AuthService:
        """Create AuthService for testing."""
        with patch("bff_service.services.auth_service.JWTService"), \
             patch("bff_service.services.auth_service.PasswordService") as mock_pwd, \
             patch("bff_service.services.auth_service.get_settings") as mock_settings:
            mock_pwd.return_value = MagicMock(hash=MagicMock(return_value="hashed_password"))
            mock_settings.return_value = MagicMock(jwt_refresh_token_expire_days=30)
            return AuthService(session=mock_session)

    @pytest.mark.asyncio
    async def test_register_user_success(self, service: AuthService) -> None:
        """Test successful user registration."""
        email = "test@example.com"
        password = "__REDACTADO_PASSWORD__!"
        full_name = "Test User"

        user = await service.register_user(
            email=email,
            password=password,
            full_name=full_name,
        )

        assert user.email == email
        assert user.password_hash == ""  # Cleared for security
        assert user.full_name == full_name
        assert user.role == "user"

    @pytest.mark.asyncio
    async def test_register_user_with_role(self, service: AuthService) -> None:
        """Test user registration with custom role."""
        email = "admin@example.com"
        password = "__REDACTADO_PASSWORD__!"

        user = await service.register_user(
            email=email,
            password=password,
            role="admin",
        )

        assert user.role == "admin"

    @pytest.mark.asyncio
    async def test_register_user_duplicate_email(self, service: AuthService) -> None:
        """Test registration with duplicate email raises error."""
        email = "existing@example.com"

        # Make flush raise IntegrityError with email in the message
        service._session.flush.side_effect = sqlalchemy_exc.IntegrityError(
            "INSERT...", {}, Exception("duplicate key value violates unique constraint 'email'")
        )

        with pytest.raises(UserAlreadyExistsError) as exc_info:
            await service.register_user(
                email=email,
                password="__REDACTADO_PASSWORD__",
            )

        assert exc_info.value.code == "user_already_exists"
        assert email in exc_info.value.message

    @pytest.mark.asyncio
    async def test_register_user_creates_audit_log(self, service: AuthService) -> None:
        """Test that registration creates an audit log."""
        email = "audit@example.com"
        password = "__REDACTADO_PASSWORD__!"

        # Mock _log_audit to capture the call
        log_calls = []
        async def mock_log_audit(*args, **kwargs):
            log_calls.append((args, kwargs))
            return MagicMock()

        original_log_audit = service._log_audit
        service._log_audit = mock_log_audit

        try:
            await service.register_user(
                email=email,
                password=password,
                metadata={"source": "web"},
            )
        finally:
            service._log_audit = original_log_audit

        assert len(log_calls) == 1
        _, call_kwargs = log_calls[0]
        assert call_kwargs["event_type"] == AuditEvent.REGISTER
        assert call_kwargs["event_status"] == "success"
        assert call_kwargs["metadata"] == {"source": "web"}


class TestAuthenticateUser:
    """Tests for authenticate_user method."""

    @pytest.fixture
    def active_user(self) -> AuthUser:
        """Create an active user for testing."""
        return AuthUser(
            id=uuid4(),
            user_id=uuid4(),
            tenant_id=uuid4(),
            email="user@example.com",
            password_hash="hashed_password",
            full_name="Test User",
            role="user",
            is_active=True,
        )

    @pytest.fixture
    def service(self, mock_session, active_user) -> AuthService:
        """Create AuthService for testing."""
        # Setup mock result to return active_user
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = active_user
        mock_session.execute.return_value = mock_result

        with patch("bff_service.services.auth_service.JWTService") as mock_jwt, \
             patch("bff_service.services.auth_service.PasswordService") as mock_pwd, \
             patch("bff_service.services.auth_service.get_settings") as mock_settings:
            mock_jwt.return_value = MagicMock(
                create_token_pair=MagicMock(return_value=TokenPair(
                    access_token="access_token",
                    refresh_token="refresh_token",
                    expires_in=3600,
                )),
                hash_token=MagicMock(return_value="token_hash"),
            )
            mock_pwd.return_value = MagicMock(verify=MagicMock(return_value=True))
            mock_settings.return_value = MagicMock(jwt_refresh_token_expire_days=30)
            return AuthService(session=mock_session)

    @pytest.mark.asyncio
    async def test_authenticate_success(self, service: AuthService) -> None:
        """Test successful authentication."""
        tokens = await service.authenticate_user(
            email="user@example.com",
            password="__REDACTADO_PASSWORD__",
            ip_address="127.0.0.1",
            user_agent="test-agent",
        )

        assert tokens.access_token == "access_token"
        assert tokens.refresh_token == "refresh_token"

    @pytest.mark.asyncio
    async def test_authenticate_user_not_found(self, mock_session) -> None:
        """Test authentication with non-existent user."""
        # Setup mock result to return None
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = None
        mock_session.execute.return_value = mock_result

        with patch("bff_service.services.auth_service.JWTService"), \
             patch("bff_service.services.auth_service.PasswordService"), \
             patch("bff_service.services.auth_service.get_settings"):
            service = AuthService(session=mock_session)

        with pytest.raises(InvalidCredentialsError):
            await service.authenticate_user(
                email="notfound@example.com",
                password="__REDACTADO_PASSWORD__",
            )

    @pytest.mark.asyncio
    async def test_authenticate_wrong_password(self, service: AuthService) -> None:
        """Test authentication with wrong password."""
        # Make password verify return False
        service._password.verify = MagicMock(return_value=False)

        with pytest.raises(InvalidCredentialsError):
            await service.authenticate_user(
                email="user@example.com",
                password="__REDACTADO_PASSWORD__",
            )

    @pytest.mark.asyncio
    async def test_authenticate_inactive_user(self, mock_session) -> None:
        """Test authentication with inactive user."""
        inactive_user = AuthUser(
            id=uuid4(),
            user_id=uuid4(),
            tenant_id=uuid4(),
            email="inactive@example.com",
            password_hash="hashed_password",
            is_active=False,
        )

        # Setup mock result
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = inactive_user
        mock_session.execute.return_value = mock_result

        with patch("bff_service.services.auth_service.JWTService"), \
             patch("bff_service.services.auth_service.PasswordService") as mock_pwd, \
             patch("bff_service.services.auth_service.get_settings"):
            mock_pwd.return_value = MagicMock(verify=MagicMock(return_value=True))
            service = AuthService(session=mock_session)

        with pytest.raises(UserInactiveError):
            await service.authenticate_user(
                email="inactive@example.com",
                password="__REDACTADO_PASSWORD__",
            )

    @pytest.mark.asyncio
    async def test_authenticate_logs_failed_attempt(self, service: AuthService) -> None:
        """Test that failed authentication is logged."""
        # Make password verify return False
        service._password.verify = MagicMock(return_value=False)

        # Mock _log_audit to capture the call
        log_calls = []
        async def mock_log_audit(*args, **kwargs):
            log_calls.append((args, kwargs))
            return MagicMock()

        original_log_audit = service._log_audit
        service._log_audit = mock_log_audit

        try:
            try:
                await service.authenticate_user(
                    email="user@example.com",
                    password="__REDACTADO_PASSWORD__",
                    ip_address="127.0.0.1",
                    user_agent="test-agent",
                )
            except InvalidCredentialsError:
                pass
        finally:
            service._log_audit = original_log_audit

        assert len(log_calls) == 1
        _, call_kwargs = log_calls[0]
        assert call_kwargs["event_type"] == AuditEvent.__REDACTADO_PASSWORD_CHANGE__
        assert call_kwargs["event_status"] == "failure"
        assert call_kwargs["ip_address"] == "127.0.0.1"


class TestRefreshToken:
    """Tests for refresh_token method."""

    @pytest.fixture
    def service(self, mock_session) -> AuthService:
        """Create AuthService for testing."""
        with patch("bff_service.services.auth_service.JWTService") as mock_jwt, \
             patch("bff_service.services.auth_service.PasswordService"), \
             patch("bff_service.services.auth_service.get_settings") as mock_settings:
            mock_jwt.return_value = MagicMock(
                validate_refresh_token=MagicMock(return_value=MagicMock(user_id=str(uuid4()))),
                hash_token=MagicMock(return_value="token_hash"),
                create_token_pair=MagicMock(return_value=TokenPair(
                    access_token="new_access",
                    refresh_token="new_refresh",
                    expires_in=3600,
                )),
            )
            mock_settings.return_value = MagicMock(jwt_refresh_token_expire_days=30)
            return AuthService(session=mock_session)

    @pytest.mark.asyncio
    async def test_refresh_token_success(self, service: AuthService, mock_session) -> None:
        """Test successful token refresh."""
        user_id = uuid4()
        tenant_id = uuid4()

        from bff_service.db.models import AuthRefreshToken

        stored_token = MagicMock(
            id=uuid4(),
            user_id=user_id,
            tenant_id=tenant_id,
            token_hash="token_hash",
            expires_at=datetime.now(UTC) + timedelta(days=1),
            is_revoked=False,
        )

        user = AuthUser(
            id=user_id,
            user_id=uuid4(),
            tenant_id=tenant_id,
            email="user@example.com",
            is_active=True,
        )

        # Setup mock result
        mock_result = MagicMock()
        mock_result.first.return_value = (stored_token, user)
        mock_session.execute.return_value = mock_result

        tokens = await service.refresh_token("refresh_token")

        assert tokens.access_token == "new_access"
        assert tokens.refresh_token == "new_refresh"

    @pytest.mark.asyncio
    async def test_refresh_token_invalid(self, service: AuthService) -> None:
        """Test refresh with invalid token."""
        service._jwt.validate_refresh_token = MagicMock(side_effect=Exception("Invalid token"))

        with pytest.raises(InvalidTokenError) as exc_info:
            await service.refresh_token("__REDACTADO_AUTHORIZATION_DE_MICROSERVICES_BFF__")

        assert "Invalid token" in str(exc_info.value)

    @pytest.mark.asyncio
    async def test_refresh_token_not_found(self, service: AuthService, mock_session) -> None:
        """Test refresh with non-existent token."""
        # Setup mock result to return None
        mock_result = MagicMock()
        mock_result.first.return_value = None
        mock_session.execute.return_value = mock_result

        with pytest.raises(InvalidTokenError) as exc_info:
            await service.refresh_token("not_found_token")

        assert "not found" in str(exc_info.value)


class TestRevokeToken:
    """Tests for revoke_token method."""

    @pytest.fixture
    def service(self, mock_session) -> AuthService:
        """Create AuthService for testing."""
        with patch("bff_service.services.auth_service.JWTService"), \
             patch("bff_service.services.auth_service.PasswordService"), \
             patch("bff_service.services.auth_service.get_settings"):
            return AuthService(session=mock_session)

    @pytest.mark.asyncio
    async def test_revoke_token_success(self, service: AuthService, mock_session) -> None:
        """Test successful token revocation."""
        token = MagicMock(
            id=uuid4(),
            user_id=uuid4(),
            tenant_id=uuid4(),
            token_hash="hash",
            is_revoked=False,
        )

        # Setup mock result
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = token
        mock_session.execute.return_value = mock_result

        await service.revoke_token("refresh_token", ip_address="127.0.0.1")

        assert token.is_revoked is True
        assert token.revoked_at is not None

    @pytest.mark.asyncio
    async def test_revoke_token_not_found(self, service: AuthService, mock_session) -> None:
        """Test revoking non-existent token."""
        # Setup mock result to return None
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = None
        mock_session.execute.return_value = mock_result

        with pytest.raises(InvalidTokenError):
            await service.revoke_token("not_found_token")


class TestChangePassword:
    """Tests for change_password method."""

    @pytest.fixture
    def user(self) -> AuthUser:
        """Create a user for testing."""
        return AuthUser(
            id=uuid4(),
            user_id=uuid4(),
            tenant_id=uuid4(),
            email="user@example.com",
            password_hash="old_hashed_password",
            is_active=True,
        )

    @pytest.fixture
    def service(self, mock_session, user) -> AuthService:
        """Create AuthService for testing."""
        # Setup mock result to return user
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = user
        mock_result.scalars.return_value.all.return_value = []
        mock_session.execute.return_value = mock_result

        with patch("bff_service.services.auth_service.JWTService"), \
             patch("bff_service.services.auth_service.PasswordService") as mock_pwd, \
             patch("bff_service.services.auth_service.get_settings"):
            mock_pwd.return_value = MagicMock(
                verify=MagicMock(return_value=True),
                hash=MagicMock(return_value="new_hashed_password"),
            )
            return AuthService(session=mock_session)

    @pytest.mark.asyncio
    async def test_change_password_success(self, service: AuthService, user: AuthUser) -> None:
        """Test successful password change."""
        await service.change_password(
            user_id=user.id,
            current_password="old_password",
            new_password="__REDACTADO_NEW_PASSWORD__",
        )

        assert user.password_hash == "new_hashed_password"

    @pytest.mark.asyncio
    async def test_change_password_wrong_current(self, service: AuthService, user: AuthUser) -> None:
        """Test password change with wrong current password."""
        service._password.verify = MagicMock(return_value=False)

        with pytest.raises(InvalidCredentialsError):
            await service.change_password(
                user_id=user.id,
                current_password="wrong_password",
                new_password="__REDACTADO_NEW_PASSWORD__",
            )

    @pytest.mark.asyncio
    async def test_change_password_user_not_found(self, mock_session) -> None:
        """Test password change for non-existent user."""
        # Setup mock result to return None
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = None
        mock_session.execute.return_value = mock_result

        with patch("bff_service.services.auth_service.JWTService"), \
             patch("bff_service.services.auth_service.PasswordService"), \
             patch("bff_service.services.auth_service.get_settings"):
            from bff_service.services.auth_service import AuthError, AuthService
            service = AuthService(session=mock_session)

        with pytest.raises(AuthError):
            await service.change_password(
                user_id=uuid4(),
                current_password="password",
                new_password="__REDACTADO_NEW_PASSWORD__",
            )


class TestGetUser:
    """Tests for get_user_by_id and get_user_by_email methods."""

    @pytest.fixture
    def service(self, mock_session) -> AuthService:
        """Create AuthService for testing."""
        with patch("bff_service.services.auth_service.JWTService"), \
             patch("bff_service.services.auth_service.PasswordService"), \
             patch("bff_service.services.auth_service.get_settings"):
            return AuthService(session=mock_session)

    @pytest.mark.asyncio
    async def test_get_user_by_id_found(self, service: AuthService, mock_session) -> None:
        """Test finding user by ID."""
        user = AuthUser(
            id=uuid4(),
            user_id=uuid4(),
            tenant_id=uuid4(),
            email="user@example.com",
            password_hash="hashed_password",
            is_active=True,
        )

        # Setup mock result
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = user
        mock_session.execute.return_value = mock_result

        result = await service.get_user_by_id(user.id)

        assert result is not None
        assert result.id == user.id
        assert result.password_hash == ""  # Should be cleared

    @pytest.mark.asyncio
    async def test_get_user_by_id_not_found(self, service: AuthService, mock_session) -> None:
        """Test finding non-existent user by ID."""
        # Setup mock result to return None
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = None
        mock_session.execute.return_value = mock_result

        result = await service.get_user_by_id(uuid4())

        assert result is None

    @pytest.mark.asyncio
    async def test_get_user_by_email_found(self, service: AuthService, mock_session) -> None:
        """Test finding user by email."""
        user = AuthUser(
            id=uuid4(),
            user_id=uuid4(),
            tenant_id=uuid4(),
            email="user@example.com",
            password_hash="hashed_password",
            is_active=True,
        )

        # Setup mock result
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = user
        mock_session.execute.return_value = mock_result

        result = await service.get_user_by_email("user@example.com")

        assert result is not None
        assert result.email == "user@example.com"
        assert result.password_hash == ""  # Should be cleared

    @pytest.mark.asyncio
    async def test_get_user_by_email_not_found(self, service: AuthService, mock_session) -> None:
        """Test finding non-existent user by email."""
        # Setup mock result to return None
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = None
        mock_session.execute.return_value = mock_result

        result = await service.get_user_by_email("notfound@example.com")

        assert result is None


class TestCreateRefreshToken:
    """Tests for create_refresh_token method."""

    @pytest.fixture
    def service(self, mock_session) -> AuthService:
        """Create AuthService for testing."""
        with patch("bff_service.services.auth_service.JWTService") as mock_jwt, \
             patch("bff_service.services.auth_service.PasswordService"), \
             patch("bff_service.services.auth_service.get_settings") as mock_settings:
            mock_jwt.return_value = MagicMock(hash_token=MagicMock(return_value="hashed_token"))
            mock_settings.return_value = MagicMock(jwt_refresh_token_expire_days=30)
            return AuthService(session=mock_session)

    @pytest.mark.asyncio
    async def test_create_refresh_token_success(self, service: AuthService) -> None:
        """Test successful refresh token creation."""
        user_id = uuid4()
        tenant_id = uuid4()

        token = await service.create_refresh_token(
            user_id=user_id,
            tenant_id=tenant_id,
            refresh_token="refresh_token_value",
            device_info="iPhone",
            ip_address="127.0.0.1",
            user_agent="test-agent",
        )

        assert token.user_id == user_id
        assert token.tenant_id == tenant_id
        assert token.token_hash == "hashed_token"
        assert token.device_info == "iPhone"
        assert token.last_used_ip == "127.0.0.1"

    @pytest.mark.asyncio
    async def test_create_refresh_token_expiration(self, service: AuthService) -> None:
        """Test that refresh token has correct expiration."""
        user_id = uuid4()
        tenant_id = uuid4()

        token = await service.create_refresh_token(
            user_id=user_id,
            tenant_id=tenant_id,
            refresh_token="refresh_token_value",
        )

        # Should expire approximately 30 days from now
        expected_expiry = datetime.now(UTC) + timedelta(days=30)
        difference = abs((token.expires_at - expected_expiry).total_seconds())
        assert difference < 5  # Allow 5 seconds tolerance

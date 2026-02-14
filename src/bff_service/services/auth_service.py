"""Authentication service for BFF API Gateway.

Handles user registration, login, token management, and password changes.
"""

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from pydantic import EmailStr, ValidationError
from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.exc import IntegrityError

from bff_service.config import get_settings
from bff_service.db.models import AuthAuditLog, AuthRefreshToken, AuthUser, Tenant
from bff_service.security.jwt import JWTService, TokenPair, TokenPayload
from bff_service.security.password import PasswordService


class AuthError(Exception):
    """Base exception for authentication errors."""

    def __init__(self, message: str, code: str = "auth_error") -> None:
        """Initialize auth error.

        Args:
            message: Error message
            code: Error code for client handling
        """
        self.message = message
        self.code = code
        super().__init__(message)


class UserAlreadyExistsError(AuthError):
    """Raised when attempting to register a user that already exists."""

    def __init__(self, email: str) -> None:
        """Initialize error.

        Args:
            email: The email that already exists
        """
        super().__init__(
            message=f"User with email {email} already exists",
            code="user_already_exists",
        )


class InvalidCredentialsError(AuthError):
    """Raised when login credentials are invalid."""

    def __init__(self) -> None:
        """Initialize error."""
        super().__init__(
            message="Invalid email or password",
            code="invalid_credentials",
        )


class InvalidTokenError(AuthError):
    """Raised when a token is invalid or expired."""

    def __init__(self, message: str = "Invalid or expired token") -> None:
        """Initialize error.

        Args:
            message: Error message
        """
        super().__init__(message=message, code="__REDACTADO_AUTHORIZATION_DE_MICROSERVICES_BFF__")


class UserInactiveError(AuthError):
    """Raised when attempting to authenticate an inactive user."""

    def __init__(self) -> None:
        """Initialize error."""
        super().__init__(
            message="User account is inactive",
            code="user_inactive",
        )


class TokenRevokedError(AuthError):
    """Raised when attempting to use a revoked refresh token."""

    def __init__(self) -> None:
        """Initialize error."""
        super().__init__(
            message="Refresh token has been revoked",
            code="token_revoked",
        )


class AuditEvent:
    """Audit event types for logging."""

    REGISTER = "register"
    LOGIN = "login"
    LOGOUT = "logout"
    REFRESH = "refresh"
    PASSWORD_CHANGE = "password_change"
    __REDACTADO_PASSWORD_CHANGE__ = "__REDACTADO_PASSWORD_CHANGE__"


class AuthService:
    """Service for authentication operations.

    Handles:
    - User registration with email/password
    - Login with credential validation
    - JWT token creation and refresh
    - Token revocation (logout)
    - Password changes
    - Audit logging for all events
    """

    def __init__(self, session: AsyncSession) -> None:
        """Initialize auth service.

        Args:
            session: Database session
        """
        self._session = session
        self._jwt = JWTService()
        self._password = PasswordService()
        self._settings = get_settings()

    async def register_user(
        self,
        email: str,
        password: str,
        full_name: str | None = None,
        role: str = "user",
        metadata: dict[str, Any] | None = None,
    ) -> AuthUser:
        """Register a new user.

        Args:
            email: User email address
            password: Plain text password
            full_name: User's full name (optional)
            role: User role (default: "user")
            metadata: Additional metadata for audit log

        Returns:
            Created AuthUser instance

        Raises:
            UserAlreadyExistsError: If email is already registered
        """
        # Hash the password
        password_hash = self._password.hash(password)

        # Generate tenant_id upfront
        tenant_id = uuid4()

        # Ensure tenant exists (auto-provision)
        tenant_code = f"auto-{str(tenant_id)[:8]}"
        tenant = Tenant(
            id=tenant_id,
            code=tenant_code,
            name=f"Tenant for {email}",
            is_active=True,
            settings={},
        )
        self._session.add(tenant)

        # Create user with the same tenant_id
        user = AuthUser(
            email=email,
            password_hash=password_hash,
            full_name=full_name,
            role=role,
            tenant_id=tenant_id,
        )

        try:
            self._session.add(user)
            await self._session.flush()

            # Log audit event
            await self._log_audit(
                user_id=user.id,
                tenant_id=user.tenant_id,
                event_type=AuditEvent.REGISTER,
                event_status="success",
                metadata=metadata or {},
            )

            await self._session.commit()
            await self._session.refresh(user)

            # Detach user from session to prevent further modifications
            # from being persisted. Also clear password hash for security.
            self._session.expunge(user)  # Detach from session
            user.password_hash = ""  # type: ignore[assignment]  # Safe to modify now

            return user

        except IntegrityError as e:
            await self._session.rollback()
            if "email" in str(e.orig):
                raise UserAlreadyExistsError(email) from e
            raise AuthError("Failed to create user") from e

    async def authenticate_user(
        self,
        email: str,
        password: str,
        device_info: str | None = None,
        ip_address: str | None = None,
        user_agent: str | None = None,
        request_id: str | None = None,
    ) -> TokenPair:
        """Authenticate a user and create tokens.

        Args:
            email: User email address
            password: Plain text password
            device_info: Device information for token tracking
            ip_address: Client IP address
            user_agent: Client user agent
            request_id: Request correlation ID

        Returns:
            TokenPair with access and refresh tokens

        Raises:
            InvalidCredentialsError: If credentials are invalid
            UserInactiveError: If user account is inactive
        """
        # Find user by email
        result = await self._session.execute(
            select(AuthUser).where(AuthUser.email == email)
        )
        user = result.scalar_one_or_none()

        # Check user exists and password is correct
        if not user or not self._password.verify(password, user.password_hash):
            # Log failed login attempt
            if user:
                await self._log_audit(
                    user_id=user.id,
                    tenant_id=user.tenant_id,
                    event_type=AuditEvent.__REDACTADO_PASSWORD_CHANGE__,
                    event_status="failure",
                    ip_address=ip_address,
                    user_agent=user_agent,
                    request_id=request_id,
                )
            raise InvalidCredentialsError()

        # Check user is active
        if not user.is_active:
            raise UserInactiveError()

        # Update last login
        user.last_login_at = datetime.now(UTC)

        # Create tokens
        token_pair = self._jwt.create_token_pair(
            user_id=user.user_id,
            tenant_id=user.tenant_id,
            email=user.email,
            role=user.role,
        )

        # Store refresh token
        await self.create_refresh_token(
            user_id=user.id,
            tenant_id=user.tenant_id,
            refresh_token=token_pair.refresh_token,
            device_info=device_info,
            ip_address=ip_address,
            user_agent=user_agent,
        )

        # Log successful login
        await self._log_audit(
            user_id=user.id,
            tenant_id=user.tenant_id,
            event_type=AuditEvent.LOGIN,
            event_status="success",
            ip_address=ip_address,
            user_agent=user_agent,
            request_id=request_id,
        )

        await self._session.commit()

        return token_pair

    async def refresh_token(
        self,
        refresh_token: str,
        ip_address: str | None = None,
        user_agent: str | None = None,
        request_id: str | None = None,
    ) -> TokenPair:
        """Refresh an access token using a refresh token.

        Args:
            refresh_token: Current refresh token
            ip_address: Client IP address
            user_agent: Client user agent
            request_id: Request correlation ID

        Returns:
            New TokenPair with new access and refresh tokens

        Raises:
            InvalidTokenError: If token is invalid or expired
            TokenRevokedError: If token has been revoked
        """
        # Validate token
        try:
            payload = self._jwt.validate_refresh_token(refresh_token)
        except Exception as e:
            raise InvalidTokenError(str(e)) from e

        # Find the stored refresh token
        token_hash = self._jwt.hash_token(refresh_token)
        result = await self._session.execute(
            select(AuthRefreshToken, AuthUser).join(
                AuthUser, AuthRefreshToken.user_id == AuthUser.id
            ).where(
                and_(
                    AuthRefreshToken.token_hash == token_hash,
                    AuthRefreshToken.is_revoked == False,
                )
            )
        )
        row = result.first()

        if not row:
            raise InvalidTokenError("Refresh token not found")

        stored_token, user = row

        # Check if expired
        if stored_token.expires_at < datetime.now(UTC):
            raise InvalidTokenError("Refresh token has expired")

        # Check user is still active
        if not user.is_active:
            raise UserInactiveError()

        # Create new tokens
        new_token_pair = self._jwt.create_token_pair(
            user_id=user.user_id,
            tenant_id=user.tenant_id,
            email=user.email,
            role=user.role,
        )

        # Revoke old token and create new one
        await self._rotate_refresh_token(
            old_token_id=stored_token.id,
            new_token=new_token_pair.refresh_token,
            ip_address=ip_address,
            user_agent=user_agent,
        )

        # Log refresh event
        await self._log_audit(
            user_id=user.id,
            tenant_id=user.tenant_id,
            event_type=AuditEvent.REFRESH,
            event_status="success",
            ip_address=ip_address,
            user_agent=user_agent,
            request_id=request_id,
        )

        await self._session.commit()

        return new_token_pair

    async def revoke_token(
        self,
        refresh_token: str,
        ip_address: str | None = None,
        user_agent: str | None = None,
        request_id: str | None = None,
    ) -> None:
        """Revoke a refresh token (logout).

        Args:
            refresh_token: Refresh token to revoke
            ip_address: Client IP address
            user_agent: Client user agent
            request_id: Request correlation ID

        Raises:
            InvalidTokenError: If token is not found
        """
        # Hash and find token
        token_hash = self._jwt.hash_token(refresh_token)
        result = await self._session.execute(
            select(AuthRefreshToken).where(
                and_(
                    AuthRefreshToken.token_hash == token_hash,
                    AuthRefreshToken.is_revoked == False,
                )
            )
        )
        stored_token = result.scalar_one_or_none()

        if not stored_token:
            raise InvalidTokenError("Refresh token not found")

        # Revoke token
        stored_token.is_revoked = True
        stored_token.revoked_at = datetime.now(UTC)

        # Log logout event
        await self._log_audit(
            user_id=stored_token.user_id,
            tenant_id=stored_token.tenant_id,
            event_type=AuditEvent.LOGOUT,
            event_status="success",
            ip_address=ip_address,
            user_agent=user_agent,
            request_id=request_id,
        )

        await self._session.commit()

    async def change_password(
        self,
        user_id: UUID,
        current_password: str,
        new_password: str,
        ip_address: str | None = None,
        user_agent: str | None = None,
        request_id: str | None = None,
    ) -> None:
        """Change a user's password.

        Args:
            user_id: User's internal database ID (not user_id)
            current_password: Current password for verification
            new_password: New password to set
            ip_address: Client IP address
            user_agent: Client user agent
            request_id: Request correlation ID

        Raises:
            InvalidCredentialsError: If current password is incorrect
            AuthError: If user not found
        """
        # Find user
        result = await self._session.execute(
            select(AuthUser).where(AuthUser.id == user_id)
        )
        user = result.scalar_one_or_none()

        if not user:
            raise AuthError("User not found")

        # Verify current password
        if not self._password.verify(current_password, user.password_hash):
            raise InvalidCredentialsError()

        # Update password
        user.password_hash = self._password.hash(new_password)
        user.updated_at = datetime.now(UTC)

        # Revoke all existing refresh tokens for security
        await self._session.execute(
            select(AuthRefreshToken).where(
                and_(
                    AuthRefreshToken.user_id == user_id,
                    AuthRefreshToken.is_revoked == False,
                )
            )
        )
        # Update all tokens to revoked
        await self._session.execute(
            select(AuthRefreshToken).where(
                and_(
                    AuthRefreshToken.user_id == user_id,
                    AuthRefreshToken.is_revoked == False,
                )
            )
        )
        # Use update statement
        await self._session.execute(
            select(AuthRefreshToken).where(
                and_(
                    AuthRefreshToken.user_id == user_id,
                    AuthRefreshToken.is_revoked == False,
                )
            )
        )
        # Actually revoke all tokens
        stmt = (
            select(AuthRefreshToken)
            .where(
                and_(
                    AuthRefreshToken.user_id == user_id,
                    AuthRefreshToken.is_revoked == False,
                )
            )
        )
        result = await self._session.execute(stmt)
        tokens = result.scalars().all()
        for token in tokens:
            token.is_revoked = True
            token.revoked_at = datetime.now(UTC)

        # Log password change
        await self._log_audit(
            user_id=user.id,
            tenant_id=user.tenant_id,
            event_type=AuditEvent.PASSWORD_CHANGE,
            event_status="success",
            ip_address=ip_address,
            user_agent=user_agent,
            request_id=request_id,
        )

        await self._session.commit()

    async def create_refresh_token(
        self,
        user_id: UUID,
        tenant_id: UUID,
        refresh_token: str,
        device_info: str | None = None,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> AuthRefreshToken:
        """Create and store a refresh token.

        Args:
            user_id: User's internal database ID
            tenant_id: Tenant UUID
            refresh_token: Refresh token string
            device_info: Device information
            ip_address: Client IP address
            user_agent: Client user agent

        Returns:
            Created AuthRefreshToken instance
        """
        token_hash = self._jwt.hash_token(refresh_token)
        expires_at = datetime.now(UTC) + timedelta(
            days=self._settings.jwt_refresh_token_expire_days
        )

        stored_token = AuthRefreshToken(
            user_id=user_id,
            tenant_id=tenant_id,
            token_hash=token_hash,
            device_info=device_info,
            expires_at=expires_at,
            last_used_at=datetime.now(UTC),
            last_used_ip=ip_address,
            last_used_user_agent=user_agent,
        )

        self._session.add(stored_token)
        await self._session.flush()

        return stored_token

    async def _rotate_refresh_token(
        self,
        old_token_id: UUID,
        new_token: str,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> AuthRefreshToken:
        """Rotate a refresh token (revoke old, create new).

        Args:
            old_token_id: ID of the old token to revoke
            new_token: New refresh token string
            ip_address: Client IP address
            user_agent: Client user agent

        Returns:
            New AuthRefreshToken instance
        """
        # Find and revoke old token
        result = await self._session.execute(
            select(AuthRefreshToken).where(AuthRefreshToken.id == old_token_id)
        )
        old_token = result.scalar_one()

        old_token.is_revoked = True
        old_token.revoked_at = datetime.now(UTC)

        # Create new token
        token_hash = self._jwt.hash_token(new_token)
        expires_at = datetime.now(UTC) + timedelta(
            days=self._settings.jwt_refresh_token_expire_days
        )

        new_stored_token = AuthRefreshToken(
            user_id=old_token.user_id,
            tenant_id=old_token.tenant_id,
            token_hash=token_hash,
            device_info=old_token.device_info,
            expires_at=expires_at,
            last_used_at=datetime.now(UTC),
            last_used_ip=ip_address,
            last_used_user_agent=user_agent,
        )

        self._session.add(new_stored_token)

        # Link old to new
        await self._session.flush()
        old_token.rotated_to_id = new_stored_token.id

        return new_stored_token

    async def _log_audit(
        self,
        user_id: UUID,
        tenant_id: UUID,
        event_type: str,
        event_status: str,
        ip_address: str | None = None,
        user_agent: str | None = None,
        request_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> AuthAuditLog:
        """Log an authentication event to the audit table.

        Args:
            user_id: User's internal database ID
            tenant_id: Tenant UUID
            event_type: Type of event (login, logout, etc.)
            event_status: Status of event (success, failure)
            ip_address: Client IP address
            user_agent: Client user agent
            request_id: Request correlation ID
            metadata: Additional metadata

        Returns:
            Created AuthAuditLog instance
        """
        audit_log = AuthAuditLog(
            user_id=user_id,
            tenant_id=tenant_id,
            event_type=event_type,
            event_status=event_status,
            ip_address=ip_address,
            user_agent=user_agent,
            request_id=request_id,
            metadata=metadata or {},
        )

        self._session.add(audit_log)
        await self._session.flush()

        return audit_log

    async def get_user_by_id(self, user_id: UUID) -> AuthUser | None:
        """Get a user by their internal database ID.

        Args:
            user_id: User's internal database ID

        Returns:
            AuthUser instance or None
        """
        result = await self._session.execute(
            select(AuthUser).where(AuthUser.id == user_id)
        )
        user = result.scalar_one_or_none()

        if user:
            # Remove password hash from returned object
            user.password_hash = ""  # type: ignore[assignment]

        return user

    async def get_user_by_email(self, email: str) -> AuthUser | None:
        """Get a user by their email address.

        Args:
            email: User email address

        Returns:
            AuthUser instance or None
        """
        result = await self._session.execute(
            select(AuthUser).where(AuthUser.email == email)
        )
        user = result.scalar_one_or_none()

        if user:
            # Remove password hash from returned object
            user.password_hash = ""  # type: ignore[assignment]

        return user

"""Authentication API routes for BFF API Gateway.

Provides endpoints for user registration, login, token refresh, logout,
password changes, and getting current user info.
"""

import logging
from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

logger = logging.getLogger(__name__)

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordRequestForm
from pydantic import BaseModel, EmailStr, Field, field_validator, ValidationInfo
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from bff_service.api.dependencies import (
    AuthCurrentUser,
    AuthRateLimiterDep,
    AuthServiceDep,
    AuditServiceDep,
    CurrentUser,
    DbSession,
)
from bff_service.db.models import AuthOneTimeToken, AuthRefreshToken, AuthUser
from bff_service.db.models import TokenType as OTTokenType
from bff_service.observability.logging_config import log_audit_event
from bff_service.security.jwt import JWTService
from bff_service.services.audit_service import AuditService
from bff_service.config import get_settings
from bff_service.services.email_service import get_email_service
from bff_service.services.auth_service import (
    AuthError,
    AuditEvent,
    InvalidCredentialsError,
    InvalidTokenError,
    UserAlreadyExistsError,
    UserInactiveError,
)
from mtcg_common.security.password_strength import (
    get_error_message,
    validate_password as validate_password_strength,
)

router = APIRouter()


# ================================================================================
# Request/Response Schemas
# ================================================================================


class RegisterRequest(BaseModel):
    """Request schema for user registration."""

    email: EmailStr
    password: str = Field(..., min_length=8, max_length=100)
    full_name: str | None = Field(None, max_length=255)

    @field_validator("password")
    @classmethod
    def validate_password(cls, v: str, info: ValidationInfo) -> str:
        """Validate password strength.

        Checks for:
        - Common passwords
        - Keyboard patterns
        - Sequential patterns
        - Minimum entropy
        - Character variety

        Args:
            v: Password string
            info: Field validation info

        Returns:
            Validated password

        Raises:
            ValueError: If password doesn't meet requirements
        """
        # Get email from form data if available
        email = None
        if isinstance(info.data, dict):
            email = info.data.get("email")

        is_valid, errors = validate_password_strength(v, email=email)

        if not is_valid:
            # Get the first error message for user feedback
            error_msgs = [get_error_message(e) for e in errors]
            raise ValueError(f"Password validation failed: {'; '.join(error_msgs)}")

        return v


class LoginRequest(BaseModel):
    """Request schema for user login."""

    email: EmailStr
    password: str


class RefreshTokenRequest(BaseModel):
    """Request schema for token refresh."""

    refresh_token: str


class ChangePasswordRequest(BaseModel):
    """Request schema for password change."""

    current_password: str
    new_password: str = Field(..., min_length=8, max_length=100)

    @field_validator("new_password")
    @classmethod
    def validate_password(cls, v: str) -> str:
        """Validate password strength.

        Checks for:
        - Common passwords
        - Keyboard patterns
        - Sequential patterns
        - Minimum entropy
        - Character variety

        Args:
            v: Password string

        Returns:
            Validated password

        Raises:
            ValueError: If password doesn't meet requirements
        """
        is_valid, errors = validate_password_strength(v)

        if not is_valid:
            # Get the first error message for user feedback
            error_msgs = [get_error_message(e) for e in errors]
            raise ValueError(f"Password validation failed: {'; '.join(error_msgs)}")

        return v


class TokenResponse(BaseModel):
    """Response schema for token endpoints."""

    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int


_VALID_AVATAR_IDS = frozenset({"mercury", "sulfur", "fire", "night", "alembic", "air"})


class UserResponse(BaseModel):
    """Response schema for user data."""

    id: UUID  # Internal database ID
    user_id: UUID  # Public user ID
    tenant_id: UUID
    email: str
    full_name: str | None
    role: str
    avatar_id: str
    is_active: bool
    is_verified: bool
    created_at: datetime
    last_login_at: datetime | None

    model_config = {"from_attributes": True}


class UpdateProfileRequest(BaseModel):
    """Request schema for updating user profile."""

    full_name: str | None = Field(None, max_length=255)
    avatar_id: str | None = Field(None)

    @field_validator("avatar_id")
    @classmethod
    def validate_avatar_id(cls, v: str | None) -> str | None:
        if v is not None and v not in _VALID_AVATAR_IDS:
            raise ValueError(f"Avatar inválido. Opciones: {sorted(_VALID_AVATAR_IDS)}")
        return v


class UserStatsResponse(BaseModel):
    """Response schema for user collection statistics."""

    total_items: int
    total_cards: int


class ForgotPasswordRequest(BaseModel):
    """Request para solicitar reset de contraseña."""

    email: EmailStr


class ResetPasswordRequest(BaseModel):
    """Request para confirmar reset de contraseña con token."""

    token: str
    new_password: str = Field(..., min_length=8, max_length=100)

    @field_validator("new_password")
    @classmethod
    def validate_password(cls, v: str) -> str:
        is_valid, errors = validate_password_strength(v)
        if not is_valid:
            error_msgs = [get_error_message(e) for e in errors]
            raise ValueError(f"Password validation failed: {'; '.join(error_msgs)}")
        return v


class VerifyEmailRequest(BaseModel):
    """Request para verificar email con token."""

    token: str


class ResendVerificationRequest(BaseModel):
    """Request para reenviar email de verificación."""

    email: EmailStr


class DeviceResponse(BaseModel):
    """Response schema for an active session/device."""

    id: UUID
    device_info: str | None
    last_used_at: datetime | None
    last_used_ip: str | None
    last_used_user_agent: str | None
    created_at: datetime

    model_config = {"from_attributes": True}


class ErrorResponse(BaseModel):
    """Response schema for errors."""

    error: str
    code: str
    details: str | None = None


# ================================================================================
# Endpoints
# ================================================================================


@router.post(
    "/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
    responses={
        400: {"model": ErrorResponse, "description": "User already exists or invalid data"},
        429: {"model": ErrorResponse, "description": "Too many requests"},
    },
    tags=["Authentication"],
)
async def register(
    request_data: RegisterRequest,
    request: Request,  # type: ignore[name-defined]
    auth_service: AuthServiceDep,
    db_session: DbSession,
    rate_limiter: AuthRateLimiterDep,
) -> AuthUser:
    """Register a new user.

    Creates a new user account with email and password.
    The user will receive a tenant_id and user_id for multi-tenancy.

    Args:
        request_data: Registration data (email, password, optional full_name)
        request: FastAPI request
        auth_service: Authentication service
        db_session: Database session
        rate_limiter: Auth rate limiter

    Returns:
        Created user data

    Raises:
        400: If email already exists or password is invalid
        429: If rate limit is exceeded
    """
    # Check rate limit before processing
    is_allowed, error_msg = rate_limiter.check_rate_limit(request, email=request_data.email)
    if not is_allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail={"error": error_msg, "code": "rate_limit_exceeded"},
        )

    try:
        user = await auth_service.register_user(
            email=request_data.email,
            password=request_data.password,
            full_name=request_data.full_name,
        )
        # Record successful attempt
        rate_limiter.record_attempt(request, email=request_data.email, success=True)

        # Enviar email de verificación (fire-and-forget, no bloquea el registro)
        import secrets
        from datetime import timedelta
        settings = get_settings()
        token = secrets.token_urlsafe(32)
        token_hash = JWTService().hash_token(token)
        expires_at = datetime.now(UTC) + timedelta(
            hours=settings.email_verification_token_expire_hours
        )
        db_session.add(AuthOneTimeToken(
            user_id=user.id,
            token_hash=token_hash,
            token_type=OTTokenType.EMAIL_VERIFICATION,
            expires_at=expires_at,
        ))
        await db_session.flush()
        await db_session.commit()
        try:
            await get_email_service(settings).send_email_verification(
                to_email=user.email, token=token
            )
        except Exception:
            logger.error("Error enviando email de verificación a %s", user.email, exc_info=True)

        return user  # type: ignore[return-value]
    except UserAlreadyExistsError as e:
        rate_limiter.record_attempt(request, email=request_data.email, success=False)
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"error": "Registration failed", "code": "registration_failed"},
        ) from e
    except Exception:
        rate_limiter.record_attempt(request, email=request_data.email, success=False)
        raise


@router.post(
    "/login",
    response_model=TokenResponse,
    responses={
        401: {"model": ErrorResponse, "description": "Invalid credentials"},
        429: {"model": ErrorResponse, "description": "Too many requests"},
    },
    tags=["Authentication"],
)
async def login(
    request_data: LoginRequest,
    request: Request,  # type: ignore[name-defined]
    auth_service: AuthServiceDep,
    audit_service: AuditServiceDep,
    db_session: DbSession,
    rate_limiter: AuthRateLimiterDep,
) -> dict:
    """Authenticate a user and return tokens.

    Validates email/password and returns JWT access and refresh tokens.

    Args:
        request_data: Login data (email, password)
        request: FastAPI request
        auth_service: Authentication service
        audit_service: Audit service
        db_session: Database session
        rate_limiter: Auth rate limiter

    Returns:
        Token pair with access_token, refresh_token, expires_in

    Raises:
        401: If credentials are invalid or user is inactive
        429: If rate limit is exceeded
    """
    # Check rate limit before processing
    is_allowed, error_msg = rate_limiter.check_rate_limit(request, email=request_data.email)
    if not is_allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail={"error": error_msg, "code": "rate_limit_exceeded"},
        )

    # Get client info from request
    user_agent = request.headers.get("user-agent")
    from bff_service.config import get_settings as _get_settings
    from bff_service.security.trusted_ip import get_trusted_client_ip as _get_trusted_ip
    ip_address = _get_trusted_ip(
        direct_ip=request.client.host if request.client else "unknown",
        forwarded_for=request.headers.get("X-Forwarded-For"),
        real_ip=request.headers.get("X-Real-IP"),
        trusted_cidrs=_get_settings().trusted_proxy_cidrs,
    )
    request_id = getattr(request.state, "request_id", None)  # type: ignore[attr-defined]
    correlation_id = getattr(request.state, "correlation_id", None)  # type: ignore[attr-defined]

    try:
        token_pair = await auth_service.authenticate_user(
            email=request_data.email,
            password=request_data.password,
            device_info=user_agent,
            ip_address=ip_address,
            user_agent=user_agent,
            request_id=request_id,
        )

        # Extract tenant_id and user_id from the access token
        jwt_service = JWTService()
        token_payload = jwt_service.decode_token(token_pair.access_token)

        # Audit log for successful login
        await audit_service.log_auth_event(
            session=db_session,
            event_type="login_success",
            tenant_id=str(token_payload.tenant_id),
            user_id=token_payload.sub,
            success=True,
            request_id=request_id,
            correlation_id=correlation_id,
            ip_address=ip_address,
            user_agent=user_agent,
        )

        # Record successful attempt
        rate_limiter.record_attempt(request, email=request_data.email, success=True)
        return token_pair.model_dump()
    except (InvalidCredentialsError, UserInactiveError) as e:
        # Audit log for failed login
        await audit_service.log_auth_event(
            session=db_session,
            event_type="login_failed",
            tenant_id="default",  # Unknown tenant before auth
            user_id=None,
            success=False,
            error_message=e.message,
            request_id=request_id,
            correlation_id=correlation_id,
            ip_address=ip_address,
            user_agent=user_agent,
            email=request_data.email,
        )

        # Record failed attempt
        rate_limiter.record_attempt(request, email=request_data.email, success=False)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"error": e.message, "code": e.code},
        ) from e


@router.post(
    "/refresh",
    response_model=TokenResponse,
    responses={
        401: {"model": ErrorResponse, "description": "Invalid or expired refresh token"},
    },
    tags=["Authentication"],
)
async def refresh(
    request_data: RefreshTokenRequest,
    request: Request,  # type: ignore[name-defined]
    auth_service: AuthServiceDep,
    audit_service: AuditServiceDep,
    db_session: DbSession,
) -> dict:
    """Refresh an access token using a refresh token.

    Returns a new token pair and rotates the refresh token.

    Args:
        request_data: Refresh token data
        request: FastAPI request
        auth_service: Authentication service
        audit_service: Audit service
        db_session: Database session

    Returns:
        New token pair with access_token, refresh_token, expires_in

    Raises:
        401: If refresh token is invalid, expired, or revoked
    """
    # Get client info from request
    from bff_service.config import get_settings as _get_settings
    from bff_service.security.trusted_ip import get_trusted_client_ip as _get_trusted_ip
    ip_address = _get_trusted_ip(
        direct_ip=request.client.host if request.client else "unknown",
        forwarded_for=request.headers.get("X-Forwarded-For"),
        real_ip=request.headers.get("X-Real-IP"),
        trusted_cidrs=_get_settings().trusted_proxy_cidrs,
    )
    user_agent = request.headers.get("user-agent")
    request_id = getattr(request.state, "request_id", None)  # type: ignore[attr-defined]
    correlation_id = getattr(request.state, "correlation_id", None)  # type: ignore[attr-defined]

    try:
        token_pair = await auth_service.refresh_token(
            refresh_token=request_data.refresh_token,
            ip_address=ip_address,
            user_agent=user_agent,
            request_id=request_id,
        )

        # Extract tenant_id and user_id from the new access token
        jwt_service = JWTService()
        token_payload = jwt_service.decode_token(token_pair.access_token)

        # Audit log for successful token refresh
        await audit_service.log_auth_event(
            session=db_session,
            event_type="token_refresh_success",
            tenant_id=str(token_payload.tenant_id),
            user_id=token_payload.sub,
            success=True,
            request_id=request_id,
            correlation_id=correlation_id,
            ip_address=ip_address,
            user_agent=user_agent,
        )

        return token_pair.model_dump()
    except (InvalidTokenError, UserInactiveError) as e:
        # Audit log for failed token refresh
        await audit_service.log_auth_event(
            session=db_session,
            event_type="token_refresh_failed",
            tenant_id="default",
            user_id=None,
            success=False,
            error_message=e.message,
            request_id=request_id,
            correlation_id=correlation_id,
            ip_address=ip_address,
            user_agent=user_agent,
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"error": e.message, "code": e.code},
        ) from e


@router.post(
    "/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={
        401: {"model": ErrorResponse, "description": "Not authenticated"},
        400: {"model": ErrorResponse, "description": "Invalid refresh token"},
    },
    tags=["Authentication"],
)
async def logout(
    request_data: RefreshTokenRequest,
    request: Request,  # type: ignore[name-defined]
    auth_service: AuthServiceDep,
    audit_service: AuditServiceDep,
    db_session: DbSession,
) -> None:
    """Revoke a refresh token (logout).

    Invalidates the refresh token so it cannot be used again.

    Args:
        request_data: Refresh token to revoke
        request: FastAPI request
        auth_service: Authentication service
        audit_service: Audit service
        db_session: Database session

    Raises:
        400: If refresh token is not found
    """
    # Get client info from request
    from bff_service.config import get_settings as _get_settings
    from bff_service.security.trusted_ip import get_trusted_client_ip as _get_trusted_ip
    ip_address = _get_trusted_ip(
        direct_ip=request.client.host if request.client else "unknown",
        forwarded_for=request.headers.get("X-Forwarded-For"),
        real_ip=request.headers.get("X-Real-IP"),
        trusted_cidrs=_get_settings().trusted_proxy_cidrs,
    )
    user_agent = request.headers.get("user-agent")
    request_id = getattr(request.state, "request_id", None)  # type: ignore[attr-defined]
    correlation_id = getattr(request.state, "correlation_id", None)  # type: ignore[attr-defined]

    # Get user info from token before revoking
    jwt_service = JWTService()
    try:
        token_payload = jwt_service.decode_token(request_data.refresh_token)
        tenant_id = str(token_payload.tenant_id) if hasattr(token_payload, "tenant_id") else "default"
        user_id = token_payload.sub if hasattr(token_payload, "sub") else None
    except Exception:
        tenant_id = "default"
        user_id = None

    await auth_service.revoke_token(
        refresh_token=request_data.refresh_token,
        ip_address=ip_address,
        user_agent=user_agent,
        request_id=request_id,
    )

    # Audit log for logout
    await audit_service.log_auth_event(
        session=db_session,
        event_type="logout",
        tenant_id=tenant_id,
        user_id=user_id,
        success=True,
        request_id=request_id,
        correlation_id=correlation_id,
        ip_address=ip_address,
        user_agent=user_agent,
    )


@router.post(
    "/change-password",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={
        401: {"model": ErrorResponse, "description": "Not authenticated"},
        400: {"model": ErrorResponse, "description": "Invalid current password"},
    },
    tags=["Authentication"],
)
async def change_password(
    request_data: ChangePasswordRequest,
    request: Request,  # type: ignore[name-defined]
    user: AuthCurrentUser,
    auth_service: AuthServiceDep,
    db_session: DbSession,
) -> None:
    """Change the user's password.

    Requires authentication with current password.

    Args:
        request_data: Password change data (current_password, new_password)
        request: FastAPI request
        user: Current authenticated user
        auth_service: Authentication service
        db_session: Database session

    Raises:
        400: If current password is incorrect
        401: If not authenticated
    """
    # Get client info from request
    forwarded = request.headers.get("X-Forwarded-For")
    ip_address = forwarded.split(",")[0] if forwarded else request.client.host  # type: ignore[assignment]
    user_agent = request.headers.get("user-agent")

    # Find user by public user_id
    result = await db_session.execute(
        select(AuthUser).where(AuthUser.user_id == UUID(user.user_id))
    )
    db_user = result.scalar_one_or_none()

    if not db_user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"error": "User not found", "code": "user_not_found"},
        )

    try:
        await auth_service.change_password(
            user_id=db_user.id,
            current_password=request_data.current_password,
            new_password=request_data.new_password,
            ip_address=ip_address,
            user_agent=user_agent,
            request_id=getattr(request.state, "request_id", None),  # type: ignore[attr-defined]
        )
    except InvalidCredentialsError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"error": e.message, "code": e.code},
        ) from e


@router.get(
    "/me",
    response_model=UserResponse,
    responses={
        401: {"model": ErrorResponse, "description": "Not authenticated"},
    },
    tags=["Authentication"],
)
async def get_me(
    user: AuthCurrentUser,
    db_session: DbSession,
) -> AuthUser:
    """Get current user information.

    Returns the authenticated user's profile data.

    Args:
        user: Current authenticated user
        db_session: Database session

    Returns:
        User data

    Raises:
        401: If not authenticated
    """
    result = await db_session.execute(
        select(AuthUser).where(AuthUser.user_id == UUID(user.user_id))
    )
    db_user = result.scalar_one_or_none()

    if not db_user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"error": "User not found", "code": "user_not_found"},
        )

    return db_user


@router.put(
    "/profile",
    response_model=UserResponse,
    responses={
        401: {"model": ErrorResponse, "description": "Not authenticated"},
        404: {"model": ErrorResponse, "description": "User not found"},
    },
    tags=["Authentication"],
)
async def update_profile(
    request_data: UpdateProfileRequest,
    user: AuthCurrentUser,
    db_session: DbSession,
) -> AuthUser:
    """Update user profile (full_name, avatar_id).

    Args:
        request_data: Profile update data
        user: Current authenticated user
        db_session: Database session

    Returns:
        Updated user data

    Raises:
        401: If not authenticated
        404: If user not found
    """
    from datetime import UTC, datetime

    result = await db_session.execute(
        select(AuthUser).where(AuthUser.user_id == UUID(user.user_id))
    )
    db_user = result.scalar_one_or_none()

    if not db_user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"error": "User not found", "code": "user_not_found"},
        )

    if request_data.full_name is not None:
        db_user.full_name = request_data.full_name
    if request_data.avatar_id is not None:
        db_user.avatar_id = request_data.avatar_id

    db_user.updated_at = datetime.now(UTC)
    await db_session.flush()

    return db_user


@router.post(
    "/forgot-password",
    status_code=status.HTTP_202_ACCEPTED,
    tags=["Authentication"],
)
async def forgot_password(
    request: Request,
    request_data: ForgotPasswordRequest,
    db_session: DbSession,
    rate_limiter: AuthRateLimiterDep,
) -> dict:
    """Solicita reset de contraseña. Siempre retorna 202 para no revelar si el email existe."""
    import secrets
    from datetime import timedelta

    is_allowed, error_msg = rate_limiter.check_rate_limit(request, email=request_data.email)
    if not is_allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail={"error": error_msg, "code": "rate_limit_exceeded"},
        )

    result = await db_session.execute(
        select(AuthUser).where(
            AuthUser.email == request_data.email,
            AuthUser.is_active == True,  # noqa: E712
        )
    )
    user = result.scalar_one_or_none()

    if user:
        settings = get_settings()
        now = datetime.now(UTC)
        # Limpiar tokens expirados del usuario antes de crear uno nuevo
        await db_session.execute(
            delete(AuthOneTimeToken).where(
                AuthOneTimeToken.user_id == user.id,
                AuthOneTimeToken.token_type == OTTokenType.PASSWORD_RESET,
                AuthOneTimeToken.expires_at < now,
            )
        )
        token = secrets.token_urlsafe(32)
        token_hash = JWTService().hash_token(token)
        expires_at = now + timedelta(minutes=settings.password_reset_token_expire_minutes)
        db_session.add(AuthOneTimeToken(
            user_id=user.id,
            token_hash=token_hash,
            token_type=OTTokenType.PASSWORD_RESET,
            expires_at=expires_at,
        ))
        await db_session.flush()
        await db_session.commit()

        email_svc = get_email_service(settings)
        try:
            await email_svc.send_password_reset(to_email=user.email, token=token)
        except Exception:
            logger.error("Error enviando email de reset de contraseña a %s", user.email, exc_info=True)

    rate_limiter.record_attempt(request, email=request_data.email, success=False)
    return {"message": "Si el email existe, recibirás un link para restablecer tu contraseña."}


@router.post(
    "/reset-password",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={
        400: {"model": ErrorResponse, "description": "Token inválido o expirado"},
    },
    tags=["Authentication"],
)
async def reset_password(
    request_data: ResetPasswordRequest,
    db_session: DbSession,
) -> None:
    """Restablece la contraseña usando un token válido."""
    from bff_service.security.password import PasswordService

    token_hash = JWTService().hash_token(request_data.token)
    now = datetime.now(UTC)

    result = await db_session.execute(
        select(AuthOneTimeToken).where(
            AuthOneTimeToken.token_hash == token_hash,
            AuthOneTimeToken.token_type == OTTokenType.PASSWORD_RESET,
            AuthOneTimeToken.used_at.is_(None),
            AuthOneTimeToken.expires_at > now,
        )
    )
    ott = result.scalar_one_or_none()

    if not ott:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"error": "Token inválido o expirado", "code": "__REDACTADO_AUTHORIZATION_DE_MICROSERVICES_BFF__"},
        )

    user_result = await db_session.execute(
        select(AuthUser).where(AuthUser.id == ott.user_id)
    )
    user = user_result.scalar_one_or_none()

    if not user or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"error": "Token inválido o expirado", "code": "__REDACTADO_AUTHORIZATION_DE_MICROSERVICES_BFF__"},
        )

    user.password_hash = PasswordService().hash(request_data.new_password)
    user.updated_at = now
    ott.used_at = now
    await db_session.flush()
    await db_session.commit()


@router.post(
    "/verify-email",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={
        400: {"model": ErrorResponse, "description": "Token inválido o expirado"},
    },
    tags=["Authentication"],
)
async def verify_email(
    request_data: VerifyEmailRequest,
    db_session: DbSession,
) -> None:
    """Verifica el email de un usuario con el token recibido."""
    token_hash = JWTService().hash_token(request_data.token)
    now = datetime.now(UTC)

    result = await db_session.execute(
        select(AuthOneTimeToken).where(
            AuthOneTimeToken.token_hash == token_hash,
            AuthOneTimeToken.token_type == OTTokenType.EMAIL_VERIFICATION,
            AuthOneTimeToken.used_at.is_(None),
            AuthOneTimeToken.expires_at > now,
        )
    )
    ott = result.scalar_one_or_none()

    if not ott:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"error": "Token inválido o expirado", "code": "__REDACTADO_AUTHORIZATION_DE_MICROSERVICES_BFF__"},
        )

    user_result = await db_session.execute(
        select(AuthUser).where(AuthUser.id == ott.user_id)
    )
    user = user_result.scalar_one_or_none()

    if not user:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"error": "Token inválido o expirado", "code": "__REDACTADO_AUTHORIZATION_DE_MICROSERVICES_BFF__"},
        )

    user.is_verified = True
    user.verified_at = now
    user.updated_at = now
    ott.used_at = now
    await db_session.flush()
    await db_session.commit()


@router.post(
    "/resend-verification",
    status_code=status.HTTP_202_ACCEPTED,
    tags=["Authentication"],
)
async def resend_verification(
    request: Request,
    request_data: ResendVerificationRequest,
    db_session: DbSession,
    rate_limiter: AuthRateLimiterDep,
) -> dict:
    """Reenvía el email de verificación. Siempre 202 para no revelar si el email existe."""
    import secrets
    from datetime import timedelta

    is_allowed, error_msg = rate_limiter.check_rate_limit(request, email=request_data.email)
    if not is_allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail={"error": error_msg, "code": "rate_limit_exceeded"},
        )

    result = await db_session.execute(
        select(AuthUser).where(
            AuthUser.email == request_data.email,
            AuthUser.is_active == True,  # noqa: E712
            AuthUser.is_verified == False,  # noqa: E712
        )
    )
    user = result.scalar_one_or_none()

    if user:
        settings = get_settings()
        now = datetime.now(UTC)
        # Limpiar tokens expirados del usuario antes de crear uno nuevo
        await db_session.execute(
            delete(AuthOneTimeToken).where(
                AuthOneTimeToken.user_id == user.id,
                AuthOneTimeToken.token_type == OTTokenType.EMAIL_VERIFICATION,
                AuthOneTimeToken.expires_at < now,
            )
        )
        token = secrets.token_urlsafe(32)
        token_hash = JWTService().hash_token(token)
        expires_at = now + timedelta(hours=settings.email_verification_token_expire_hours)
        db_session.add(AuthOneTimeToken(
            user_id=user.id,
            token_hash=token_hash,
            token_type=OTTokenType.EMAIL_VERIFICATION,
            expires_at=expires_at,
        ))
        await db_session.flush()
        await db_session.commit()

        email_svc = get_email_service(settings)
        try:
            await email_svc.send_email_verification(to_email=user.email, token=token)
        except Exception:
            logger.error("Error reenviando email de verificación a %s", user.email, exc_info=True)

    rate_limiter.record_attempt(request, email=request_data.email, success=False)
    return {"message": "Si el email existe y no está verificado, recibirás un nuevo link."}


@router.get(
    "/devices",
    response_model=list[DeviceResponse],
    responses={
        401: {"model": ErrorResponse, "description": "Not authenticated"},
    },
    tags=["Authentication"],
)
async def list_devices(
    user: AuthCurrentUser,
    db_session: DbSession,
) -> list[AuthRefreshToken]:
    """Lista las sesiones activas del usuario autenticado.

    Retorna todos los refresh tokens no revocados y no expirados,
    ordenados por último uso descendente.
    """
    result = await db_session.execute(
        select(AuthUser).where(AuthUser.user_id == UUID(user.user_id))
    )
    db_user = result.scalar_one_or_none()

    if not db_user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"error": "User not found", "code": "user_not_found"},
        )

    now = datetime.now(UTC)
    tokens_result = await db_session.execute(
        select(AuthRefreshToken)
        .where(
            AuthRefreshToken.user_id == db_user.id,
            AuthRefreshToken.is_revoked == False,  # noqa: E712
            AuthRefreshToken.expires_at > now,
        )
        .order_by(AuthRefreshToken.last_used_at.desc())
    )
    return list(tokens_result.scalars().all())


@router.delete(
    "/devices/{device_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={
        401: {"model": ErrorResponse, "description": "Not authenticated"},
        404: {"model": ErrorResponse, "description": "Session not found"},
    },
    tags=["Authentication"],
)
async def revoke_device(
    device_id: UUID,
    user: AuthCurrentUser,
    db_session: DbSession,
) -> None:
    """Revoca una sesión específica por ID.

    Solo permite revocar sesiones propias del usuario autenticado.
    Retorna 404 tanto si no existe como si pertenece a otro usuario
    (para no revelar información de otros usuarios).
    """
    result = await db_session.execute(
        select(AuthUser).where(AuthUser.user_id == UUID(user.user_id))
    )
    db_user = result.scalar_one_or_none()

    if not db_user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"error": "Session not found", "code": "session_not_found"},
        )

    token_result = await db_session.execute(
        select(AuthRefreshToken).where(
            AuthRefreshToken.id == device_id,
            AuthRefreshToken.user_id == db_user.id,
            AuthRefreshToken.is_revoked == False,  # noqa: E712
        )
    )
    token = token_result.scalar_one_or_none()

    if not token:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"error": "Session not found", "code": "session_not_found"},
        )

    token.is_revoked = True
    token.revoked_at = datetime.now(UTC)
    await db_session.flush()


@router.get(
    "/stats",
    response_model=UserStatsResponse,
    responses={
        401: {"model": ErrorResponse, "description": "Not authenticated"},
    },
    tags=["Authentication"],
)
async def get_user_stats(
    user: AuthCurrentUser,
) -> UserStatsResponse:
    """Get user collection statistics for alchemical title computation.

    Args:
        user: Current authenticated user

    Returns:
        Collection statistics (total_items, total_cards)
    """
    from bff_service.services.library_client import LibraryServiceClient

    client = LibraryServiceClient()
    try:
        stats = await client.get_stats(
            tenant_id=user.tenant_id,
            user_id=user.user_id,
        )
        return UserStatsResponse(
            total_items=stats.get("total_items", 0),
            total_cards=stats.get("total_cards", 0),
        )
    except Exception:
        # Si el servicio no está disponible, retornar ceros sin romper el perfil
        return UserStatsResponse(total_items=0, total_cards=0)


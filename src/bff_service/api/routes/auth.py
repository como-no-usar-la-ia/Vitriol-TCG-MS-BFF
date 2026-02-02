"""Authentication API routes for BFF API Gateway.

Provides endpoints for user registration, login, token refresh, logout,
password changes, and getting current user info.
"""

from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordRequestForm
from pydantic import BaseModel, EmailStr, Field, field_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from bff_service.api.dependencies import (
    AuthCurrentUser,
    AuthServiceDep,
    CurrentUser,
    DbSession,
)
from bff_service.db.models import AuthUser
from bff_service.services.auth_service import (
    AuthError,
    AuditEvent,
    InvalidCredentialsError,
    InvalidTokenError,
    UserAlreadyExistsError,
    UserInactiveError,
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
    def validate_password(cls, v: str) -> str:
        """Validate password strength.

        Args:
            v: Password string

        Returns:
            Validated password

        Raises:
            ValueError: If password doesn't meet requirements
        """
        if not any(c.isupper() for c in v):
            raise ValueError("Password must contain at least one uppercase letter")
        if not any(c.islower() for c in v):
            raise ValueError("Password must contain at least one __REDACTADO_PASSWORDS__ letter")
        if not any(c.isdigit() for c in v):
            raise ValueError("Password must contain at least one digit")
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

        Args:
            v: Password string

        Returns:
            Validated password

        Raises:
            ValueError: If password doesn't meet requirements
        """
        if not any(c.isupper() for c in v):
            raise ValueError("Password must contain at least one uppercase letter")
        if not any(c.islower() for c in v):
            raise ValueError("Password must contain at least one __REDACTADO_PASSWORDS__ letter")
        if not any(c.isdigit() for c in v):
            raise ValueError("Password must contain at least one digit")
        return v


class TokenResponse(BaseModel):
    """Response schema for token endpoints."""

    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int


class UserResponse(BaseModel):
    """Response schema for user data."""

    id: UUID  # Internal database ID
    user_id: UUID  # Public user ID
    tenant_id: UUID
    email: str
    full_name: str | None
    role: str
    is_active: bool
    is_verified: bool
    created_at: datetime
    last_login_at: datetime | None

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
    },
    tags=["Authentication"],
)
async def register(
    request_data: RegisterRequest,
    auth_service: AuthServiceDep,
    db_session: DbSession,
) -> AuthUser:
    """Register a new user.

    Creates a new user account with email and password.
    The user will receive a tenant_id and user_id for multi-tenancy.

    Args:
        request_data: Registration data (email, password, optional full_name)
        auth_service: Authentication service
        db_session: Database session

    Returns:
        Created user data

    Raises:
        400: If email already exists or password is invalid
    """
    try:
        user = await auth_service.register_user(
            email=request_data.email,
            password=request_data.password,
            full_name=request_data.full_name,
        )
        return user  # type: ignore[return-value]
    except UserAlreadyExistsError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"error": e.message, "code": e.code},
        ) from e


@router.post(
    "/login",
    response_model=TokenResponse,
    responses={
        401: {"model": ErrorResponse, "description": "Invalid credentials"},
    },
    tags=["Authentication"],
)
async def login(
    request_data: LoginRequest,
    request: Request,  # type: ignore[name-defined]
    auth_service: AuthServiceDep,
) -> dict:
    """Authenticate a user and return tokens.

    Validates email/password and returns JWT access and refresh tokens.

    Args:
        request_data: Login data (email, password)
        request: FastAPI request
        auth_service: Authentication service

    Returns:
        Token pair with access_token, refresh_token, expires_in

    Raises:
        401: If credentials are invalid or user is inactive
    """
    # Get client info from request
    user_agent = request.headers.get("user-agent")
    forwarded = request.headers.get("X-Forwarded-For")
    ip_address = forwarded.split(",")[0] if forwarded else request.client.host  # type: ignore[assignment]

    try:
        token_pair = await auth_service.authenticate_user(
            email=request_data.email,
            password=request_data.password,
            device_info=user_agent,
            ip_address=ip_address,
            user_agent=user_agent,
            request_id=getattr(request.state, "request_id", None),  # type: ignore[attr-defined]
        )
        return token_pair.model_dump()
    except (InvalidCredentialsError, UserInactiveError) as e:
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
) -> dict:
    """Refresh an access token using a refresh token.

    Returns a new token pair and rotates the refresh token.

    Args:
        request_data: Refresh token data
        request: FastAPI request
        auth_service: Authentication service

    Returns:
        New token pair with access_token, refresh_token, expires_in

    Raises:
        401: If refresh token is invalid, expired, or revoked
    """
    # Get client info from request
    forwarded = request.headers.get("X-Forwarded-For")
    ip_address = forwarded.split(",")[0] if forwarded else request.client.host  # type: ignore[assignment]
    user_agent = request.headers.get("user-agent")

    try:
        token_pair = await auth_service.refresh_token(
            refresh_token=request_data.refresh_token,
            ip_address=ip_address,
            user_agent=user_agent,
            request_id=getattr(request.state, "request_id", None),  # type: ignore[attr-defined]
        )
        return token_pair.model_dump()
    except (InvalidTokenError, UserInactiveError) as e:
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
) -> None:
    """Revoke a refresh token (logout).

    Invalidates the refresh token so it cannot be used again.

    Args:
        request_data: Refresh token to revoke
        request: FastAPI request
        auth_service: Authentication service

    Raises:
        400: If refresh token is not found
    """
    # Get client info from request
    forwarded = request.headers.get("X-Forwarded-For")
    ip_address = forwarded.split(",")[0] if forwarded else request.client.host  # type: ignore[assignment]
    user_agent = request.headers.get("user-agent")

    await auth_service.revoke_token(
        refresh_token=request_data.refresh_token,
        ip_address=ip_address,
        user_agent=user_agent,
        request_id=getattr(request.state, "request_id", None),  # type: ignore[attr-defined]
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


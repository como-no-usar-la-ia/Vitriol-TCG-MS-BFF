"""FastAPI dependencies for BFF API Gateway.

Provides dependency injection for database sessions and authenticated users.
"""

from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from bff_service.db.models import AuthUser
from bff_service.db.session import get_async_session
from bff_service.security import auth_rate_limit
from bff_service.security.auth_rate_limit import get_auth_rate_limiter
from bff_service.services.auth_service import AuthService
from bff_service.services.audit_service import AuditService


async def get_db_session() -> AsyncSession:
    """Get a database session for the request.

    Yields:
        AsyncSession: Database session

    Note:
        The session is automatically committed on success
        and rolled back on error.
    """
    async with get_async_session() as session:
        yield session


# Type alias for dependency injection
DbSession = Annotated[AsyncSession, Depends(get_db_session)]


class CurrentUser:
    """Current authenticated user from JWT token.

    This class represents the user information extracted from the JWT token.
    It is injected into route handlers via the get_current_user dependency.
    """

    def __init__(
        self,
        user_id: str,
        tenant_id: str,
        email: str,
        role: str,
    ) -> None:
        """Initialize current user.

        Args:
            user_id: User UUID (from JWT)
            tenant_id: Tenant UUID (from JWT)
            email: User email (from JWT)
            role: User role (from JWT)
        """
        self.user_id = user_id
        self.tenant_id = tenant_id
        self.email = email
        self.role = role

    def is_admin(self) -> bool:
        """Check if user has admin role.

        Returns:
            True if user is admin, False otherwise
        """
        return self.role == "admin"

    @property
    def id(self) -> str:
        """Get user ID (alias for user_id)."""
        return self.user_id


async def get_current_user_optional(request: Request) -> CurrentUser | None:
    """Get current authenticated user from request state (optional).

    This dependency extracts user information from request state that was set
    by the JWT auth middleware. Returns None if not authenticated.

    Use this for routes that have optional authentication.

    Args:
        request: FastAPI request object

    Returns:
        CurrentUser instance or None if not authenticated

    Example:
        @app.get("/api/v1/public")
        async def public_route(user: CurrentUser | None = Depends(get_current_user_optional)):
            if user:
                return {"message": f"Hello {user.email}"}
            return {"message": "Hello anonymous"}
    """
    user_id = getattr(request.state, "user_id", None)
    tenant_id = getattr(request.state, "tenant_id", None)
    email = getattr(request.state, "email", None)
    role = getattr(request.state, "role", "user")

    if not user_id or not tenant_id or not email:
        return None

    return CurrentUser(
        user_id=user_id,
        tenant_id=tenant_id,
        email=email,
        role=role,
    )


async def get_current_user(request: Request) -> CurrentUser:
    """Get current authenticated user from request state (required).

    This dependency extracts user information from request state that was set
    by the JWT auth middleware. Raises 401 if not authenticated.

    Use this for routes that require authentication.

    Args:
        request: FastAPI request object

    Returns:
        CurrentUser instance

    Raises:
        HTTPException: 401 if not authenticated

    Example:
        @app.get("/api/v1/protected")
        async def protected_route(user: CurrentUser = Depends(get_current_user)):
            return {"message": f"Hello {user.email}"}
    """
    user_id = getattr(request.state, "user_id", None)
    tenant_id = getattr(request.state, "tenant_id", None)
    email = getattr(request.state, "email", None)
    role = getattr(request.state, "role", "user")

    if not user_id or not tenant_id or not email:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return CurrentUser(
        user_id=user_id,
        tenant_id=tenant_id,
        email=email,
        role=role,
    )


async def require_admin(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
    """Require user to have admin role.

    Use this dependency for admin-only routes.

    Args:
        user: Current authenticated user

    Returns:
        CurrentUser instance

    Raises:
        HTTPException: 403 if user is not admin

    Example:
        @app.delete("/api/v1/admin/users/{user_id}")
        async def delete_user(user: CurrentUser = Depends(require_admin)):
            return {"message": "User deleted"}
    """
    if not user.is_admin():
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin access required",
        )
    return user


# Type aliases for dependency injection
CurrentUserOptional = Annotated[CurrentUser | None, Depends(get_current_user_optional)]
AuthCurrentUser = Annotated[CurrentUser, Depends(get_current_user)]
AdminUser = Annotated[CurrentUser, Depends(require_admin)]


async def get_auth_service(session: DbSession) -> AuthService:
    """Get an auth service instance.

    Args:
        session: Database session

    Returns:
        AuthService instance
    """
    return AuthService(session)


AuthServiceDep = Annotated[AuthService, Depends(get_auth_service)]


async def get_auth_rate_limiter_dep():
    """Get the auth rate limiter instance.

    Returns:
        AuthRateLimiter instance
    """
    return get_auth_rate_limiter()


AuthRateLimiterDep = Annotated[auth_rate_limit.AuthRateLimiter, Depends(get_auth_rate_limiter_dep)]


async def get_audit_service(session: DbSession) -> AuditService:
    """Get an audit service instance.

    Args:
        session: Database session

    Returns:
        AuditService instance
    """
    return AuditService()


AuditServiceDep = Annotated[AuditService, Depends(get_audit_service)]


__all__ = [
    "get_db_session",
    "DbSession",
    "CurrentUser",
    "get_current_user",
    "get_current_user_optional",
    "require_admin",
    "CurrentUserOptional",
    "AuthCurrentUser",
    "AdminUser",
    "get_auth_service",
    "AuthServiceDep",
    "get_audit_service",
    "AuditServiceDep",
]

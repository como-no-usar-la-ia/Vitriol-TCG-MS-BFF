"""JWT token creation and validation service."""

import hashlib
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

import jwt
from pydantic import BaseModel, ValidationError

from bff_service.config import get_settings


class TokenPayload(BaseModel):
    """JWT token payload.

    Contains user identification and expiration claims.
    """

    sub: str  # user_id (UUID)
    tenant_id: str  # tenant_id (UUID)
    email: str
    role: str
    exp: int  # Expiration timestamp (Unix epoch)
    iat: int  # Issued at timestamp (Unix epoch)
    jti: str  # JWT ID (unique token identifier)
    type: str = "access"  # Token type: "access" or "refresh"

    @property
    def user_id(self) -> UUID:
        """Get user_id as UUID."""
        return UUID(self.sub)

    @property
    def tenant_id_uuid(self) -> UUID:
        """Get tenant_id as UUID."""
        return UUID(self.tenant_id)


class TokenPair(BaseModel):
    """Pair of access and refresh tokens."""

    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int  # Seconds until access token expires


class JWTService:
    """Service for creating and validating JWT tokens.

    Uses HS256 algorithm with a configurable secret key.
    Access tokens are stateless and expire after a configurable duration.
    """

    def __init__(self) -> None:
        """Initialize JWT service with settings."""
        self._settings = get_settings()

    def _get_secret_key(self) -> str:
        """Get the JWT secret key from settings."""
        return self._settings.jwt_secret_key

    def _get_algorithm(self) -> str:
        """Get the JWT algorithm from settings."""
        return self._settings.jwt_algorithm

    def create_access_token(
        self,
        user_id: UUID,
        tenant_id: UUID,
        email: str,
        role: str = "user",
        expires_delta: timedelta | None = None,
    ) -> str:
        """Create an access token.

        Args:
            user_id: User UUID
            tenant_id: Tenant UUID
            email: User email
            role: User role (default: "user")
            expires_delta: Custom expiration time (optional)

        Returns:
            Encoded JWT access token
        """
        now = datetime.now(UTC)
        if expires_delta:
            exp = now + expires_delta
        else:
            exp = now + timedelta(minutes=self._settings.jwt_access_token_expire_minutes)

        payload = {
            "sub": str(user_id),
            "tenant_id": str(tenant_id),
            "email": email,
            "role": role,
            "exp": int(exp.timestamp()),
            "iat": int(now.timestamp()),
            "jti": hashlib.sha256(f"{user_id}:{now.timestamp()}".encode()).hexdigest()[:16],
            "type": "access",
        }

        return jwt.encode(payload, self._get_secret_key(), algorithm=self._get_algorithm())

    def create_refresh_token(
        self,
        user_id: UUID,
        tenant_id: UUID,
        email: str,
        role: str = "user",
        expires_delta: timedelta | None = None,
    ) -> str:
        """Create a refresh token.

        Args:
            user_id: User UUID
            tenant_id: Tenant UUID
            email: User email
            role: User role (default: "user")
            expires_delta: Custom expiration time (optional)

        Returns:
            Encoded JWT refresh token
        """
        now = datetime.now(UTC)
        if expires_delta:
            exp = now + expires_delta
        else:
            exp = now + timedelta(days=self._settings.jwt_refresh_token_expire_days)

        payload = {
            "sub": str(user_id),
            "tenant_id": str(tenant_id),
            "email": email,
            "role": role,
            "exp": int(exp.timestamp()),
            "iat": int(now.timestamp()),
            "jti": hashlib.sha256(f"{user_id}:{now.timestamp()}".encode()).hexdigest()[:16],
            "type": "refresh",
        }

        return jwt.encode(payload, self._get_secret_key(), algorithm=self._get_algorithm())

    def create_token_pair(
        self,
        user_id: UUID,
        tenant_id: UUID,
        email: str,
        role: str = "user",
    ) -> TokenPair:
        """Create both access and refresh tokens.

        Args:
            user_id: User UUID
            tenant_id: Tenant UUID
            email: User email
            role: User role (default: "user")

        Returns:
            TokenPair with access_token, refresh_token, expires_in
        """
        access_token = self.create_access_token(user_id, tenant_id, email, role)
        refresh_token = self.create_refresh_token(user_id, tenant_id, email, role)

        return TokenPair(
            access_token=access_token,
            refresh_token=refresh_token,
            token_type="bearer",
            expires_in=self._settings.jwt_access_token_expire_minutes * 60,
        )

    def decode_token(self, token: str) -> TokenPayload:
        """Decode and validate a JWT token.

        Args:
            token: JWT token string

        Returns:
            TokenPayload with decoded claims

        Raises:
            jwt.InvalidTokenError: If token is invalid or expired
        """
        try:
            payload = jwt.decode(
                token,
                self._get_secret_key(),
                algorithms=[self._get_algorithm()],
            )
            return TokenPayload(**payload)
        except jwt.PyJWTError as e:
            raise jwt.InvalidTokenError(f"Invalid token: {e}") from e
        except ValidationError as e:
            raise jwt.InvalidTokenError(f"Invalid token payload: {e}") from e

    def validate_access_token(self, token: str) -> TokenPayload:
        """Validate an access token.

        Args:
            token: JWT access token string

        Returns:
            TokenPayload with decoded claims

        Raises:
            jwt.InvalidTokenError: If token is invalid, expired, or not an access token
        """
        payload = self.decode_token(token)
        if payload.type != "access":
            raise jwt.InvalidTokenError("Token is not an access token")
        return payload

    def validate_refresh_token(self, token: str) -> TokenPayload:
        """Validate a refresh token.

        Args:
            token: JWT refresh token string

        Returns:
            TokenPayload with decoded claims

        Raises:
            jwt.InvalidTokenError: If token is invalid, expired, or not a refresh token
        """
        payload = self.decode_token(token)
        if payload.type != "refresh":
            raise jwt.InvalidTokenError("Token is not a refresh token")
        return payload

    @staticmethod
    def hash_token(token: str) -> str:
        """Hash a token for storage in the database.

        Uses SHA256 for one-way hashing.

        Args:
            token: Plain token string

        Returns:
            Hashed token string
        """
        return hashlib.sha256(token.encode()).hexdigest()


# Global service instance
_jwt_service: JWTService | None = None


def get_jwt_service() -> JWTService:
    """Get the global JWT service instance."""
    global _jwt_service
    if _jwt_service is None:
        _jwt_service = JWTService()
    return _jwt_service

"""Service clients for communicating with downstream services."""

from bff_service.services.auth_service import (
    AuthService,
    AuthError,
    AuditEvent,
    InvalidCredentialsError,
    InvalidTokenError,
    TokenRevokedError,
    UserAlreadyExistsError,
    UserInactiveError,
)

# TODO: Add service clients as we implement them
# from bff_service.services.catalog_client import CatalogClient
# from bff_service.services.library_client import LibraryClient

__all__ = [
    "AuthService",
    "AuthError",
    "AuditEvent",
    "InvalidCredentialsError",
    "InvalidTokenError",
    "TokenRevokedError",
    "UserAlreadyExistsError",
    "UserInactiveError",
]

"""Service clients for communicating with downstream services."""

# Auth Service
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

# Base Client
from bff_service.services.base_client import (
    BaseServiceClient,
    ConflictError,
    ForbiddenError,
    InternalServiceError,
    NotFoundError as ServiceNotFoundError,
    BadRequestError as ServiceBadRequestError,
    ServiceClientError,
    ServiceTimeoutError,
    ServiceUnavailableError,
    UnauthorizedError as ServiceUnauthorizedError,
    UnprocessableEntityError,
)

# Catalog Service Client
from bff_service.services.catalog_client import CatalogServiceClient

# Library Service Client
from bff_service.services.library_client import LibraryServiceClient

# Rules Service Client
from bff_service.services.rules_client import RulesServiceClient

__all__ = [
    # Auth Service
    "AuthService",
    "AuthError",
    "AuditEvent",
    "InvalidCredentialsError",
    "InvalidTokenError",
    "TokenRevokedError",
    "UserAlreadyExistsError",
    "UserInactiveError",
    # Base Client
    "BaseServiceClient",
    "ServiceClientError",
    "ServiceUnavailableError",
    "ServiceTimeoutError",
    "ServiceBadRequestError",
    "ServiceNotFoundError",
    "ServiceUnauthorizedError",
    "ForbiddenError",
    "ConflictError",
    "UnprocessableEntityError",
    "InternalServiceError",
    # Service Clients
    "CatalogServiceClient",
    "LibraryServiceClient",
    "RulesServiceClient",
]

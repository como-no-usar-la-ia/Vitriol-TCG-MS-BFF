"""Service clients for communicating with downstream services."""

from bff_service.services.auth_client import AuthServiceClient
from bff_service.services.base_client import (
    BadRequestError as ServiceBadRequestError,
)
from bff_service.services.base_client import (
    BaseServiceClient,
    ConflictError,
    ForbiddenError,
    InternalServiceError,
    ServiceClientError,
    ServiceTimeoutError,
    ServiceUnavailableError,
    UnprocessableEntityError,
)
from bff_service.services.base_client import (
    NotFoundError as ServiceNotFoundError,
)
from bff_service.services.base_client import (
    UnauthorizedError as ServiceUnauthorizedError,
)
from bff_service.services.catalog_client import CatalogServiceClient
from bff_service.services.library_client import LibraryServiceClient
from bff_service.services.rules_client import RulesServiceClient

__all__ = [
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
    "AuthServiceClient",
]

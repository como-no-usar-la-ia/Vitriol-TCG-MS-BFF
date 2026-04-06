"""Base HTTP client for downstream services.

Provides common functionality for all service clients including:
- Async HTTP requests with httpx
- Retry logic with exponential backoff
- Error handling and logging
- Tenant/User context propagation
"""

import asyncio
import time
from collections.abc import Callable, Mapping
from typing import Any, TypeVar
from uuid import UUID

import httpx
from structlog import get_logger

from bff_service.config import get_settings
from bff_service.observability.logging_config import log_query_event

logger = get_logger(__name__)

T = TypeVar("T")


class ServiceClientError(Exception):
    """Base exception for service client errors."""

    def __init__(self, message: str, service: str, status_code: int | None = None) -> None:
        """Initialize service client error.

        Args:
            message: Error message
            service: Service name (e.g., "catalog", "library")
            status_code: HTTP status code if available
        """
        self.service = service
        self.status_code = status_code
        self.message = message
        super().__init__(f"[{service}] {message}")


class ServiceUnavailableError(ServiceClientError):
    """Raised when downstream service is unavailable."""


class ServiceTimeoutError(ServiceClientError):
    """Raised when downstream service request times out."""


class BadRequestError(ServiceClientError):
    """Raised when downstream service returns 400 Bad Request."""


class NotFoundError(ServiceClientError):
    """Raised when downstream service returns 404 Not Found."""


class UnauthorizedError(ServiceClientError):
    """Raised when downstream service returns 401 Unauthorized."""


class ForbiddenError(ServiceClientError):
    """Raised when downstream service returns 403 Forbidden."""


class ConflictError(ServiceClientError):
    """Raised when downstream service returns 409 Conflict."""


class UnprocessableEntityError(ServiceClientError):
    """Raised when downstream service returns 422 Unprocessable Entity."""


class InternalServiceError(ServiceClientError):
    """Raised when downstream service returns 500 Internal Server Error."""


def _status_code_to_error(
    status_code: int,
    service: str,
    detail: str | None = None,
) -> ServiceClientError:
    """Convert HTTP status code to appropriate exception.

    Args:
        status_code: HTTP status code
        service: Service name
        detail: Optional error detail

    Returns:
        Appropriate ServiceClientError subclass
    """
    message = detail or f"Service returned status {status_code}"

    if status_code == 400:
        return BadRequestError(message, service, status_code)
    if status_code == 401:
        return UnauthorizedError(message, service, status_code)
    if status_code == 403:
        return ForbiddenError(message, service, status_code)
    if status_code == 404:
        return NotFoundError(message, service, status_code)
    if status_code == 409:
        return ConflictError(message, service, status_code)
    if status_code == 422:
        return UnprocessableEntityError(message, service, status_code)
    if 500 <= status_code < 600:
        return InternalServiceError(message, service, status_code)

    return ServiceClientError(message, service, status_code)


class BaseServiceClient:
    """Base HTTP client for downstream services.

    Provides:
    - Async HTTP requests with httpx
    - Retry logic with exponential backoff
    - Error handling and logging
    - Tenant/User context propagation
    """

    # Status codes that should not be retried
    NON_RETRYABLE_STATUS_CODES = {400, 401, 403, 404, 409, 422}

    def __init__(
        self,
        base_url: str,
        service_name: str,
        timeout: float | None = None,
        max_retries: int | None = None,
        retry_backoff_factor: float | None = None,
    ) -> None:
        """Initialize base service client.

        Args:
            base_url: Base URL of the downstream service
            service_name: Name of the service (for logging/errors)
            timeout: Request timeout in seconds (default from config)
            max_retries: Maximum number of retry attempts (default from config)
            retry_backoff_factor: Multiplier for exponential backoff (default from config)
        """
        settings = get_settings()
        self._base_url = base_url.rstrip("/")
        self._service_name = service_name
        self._timeout = timeout or settings.service_timeout_seconds
        self._max_retries = max_retries if max_retries is not None else settings.service_max_retries
        self._retry_backoff_factor = retry_backoff_factor if retry_backoff_factor is not None else settings.service_backoff_factor

        self._client: httpx.AsyncClient | None = None

    async def _get_client(self) -> httpx.AsyncClient:
        """Get or create HTTP client.

        Returns:
            Async HTTP client
        """
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                base_url=self._base_url,
                timeout=self._timeout,
            )
        return self._client

    async def close(self) -> None:
        """Close the HTTP client.

        Should be called when shutting down the service.
        """
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    def _build_headers(
        self,
        tenant_id: UUID | str | None = None,
        user_id: UUID | str | None = None,
        additional_headers: Mapping[str, str] | None = None,
    ) -> dict[str, str]:
        """Build request headers with tenant/user context.

        Args:
            tenant_id: Tenant ID for multi-tenancy
            user_id: User ID for context
            additional_headers: Additional headers to include

        Returns:
            Dictionary of headers
        """
        headers = {
            "Content-Type": "application/json",
            "User-Agent": "mtcg-bff/1.0",
        }

        # Shared secret para que downstream valide que el request proviene del BFF
        settings = get_settings()
        if settings.internal_api_secret:
            headers["X-Internal-Token"] = settings.internal_api_secret

        if tenant_id:
            headers["X-Tenant-ID"] = str(tenant_id)

        if user_id:
            headers["X-User-ID"] = str(user_id)

        if additional_headers:
            headers.update(additional_headers)

        return headers

    async def _request(
        self,
        method: str,
        path: str,
        *,
        tenant_id: UUID | str | None = None,
        user_id: UUID | str | None = None,
        params: Mapping[str, Any] | None = None,
        json_data: Mapping[str, Any] | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> Any:
        """Make HTTP request to downstream service with retry logic.

        Args:
            method: HTTP method (GET, POST, PUT, DELETE, etc.)
            path: Request path (will be appended to base_url)
            tenant_id: Tenant ID for multi-tenancy
            user_id: User ID for context
            params: Query parameters
            json_data: JSON body data
            headers: Additional headers

        Returns:
            Response JSON data

        Raises:
            ServiceClientError: On error from downstream service
        """
        client = await self._get_client()
        request_headers = self._build_headers(tenant_id, user_id, headers)
        url = path if path.startswith("http") else path

        last_error: Exception | None = None
        start_time = time.perf_counter()

        for attempt in range(self._max_retries + 1):
            try:
                response = await client.request(
                    method=method,
                    url=url,
                    params=params,
                    json=json_data,
                    headers=request_headers,
                )
                duration_ms = int((time.perf_counter() - start_time) * 1000)

                # Log successful query
                log_query_event(
                    event="query_completed",
                    target_service=self._service_name,
                    method=method,
                    path=path,
                    status_code=response.status_code,
                    duration_ms=duration_ms,
                    attempt=attempt + 1,
                )

                return self._handle_response(response)

            except httpx.TimeoutException as e:
                duration_ms = int((time.perf_counter() - start_time) * 1000)
                last_error = ServiceTimeoutError(
                    f"Request timeout: {e}", self._service_name
                )
                log_query_event(
                    event="query_failed",
                    target_service=self._service_name,
                    method=method,
                    path=path,
                    error="timeout",
                    duration_ms=duration_ms,
                    attempt=attempt + 1,
                )
                logger.warning(
                    "Service request timeout",
                    service=self._service_name,
                    method=method,
                    path=path,
                    attempt=attempt + 1,
                )

            except httpx.NetworkError as e:
                duration_ms = int((time.perf_counter() - start_time) * 1000)
                last_error = ServiceUnavailableError(
                    f"Network error: {e}", self._service_name
                )
                log_query_event(
                    event="query_failed",
                    target_service=self._service_name,
                    method=method,
                    path=path,
                    error="network_error",
                    duration_ms=duration_ms,
                    attempt=attempt + 1,
                )
                logger.warning(
                    "Service network error",
                    service=self._service_name,
                    method=method,
                    path=path,
                    attempt=attempt + 1,
                )

            except httpx.HTTPStatusError as e:
                duration_ms = int((time.perf_counter() - start_time) * 1000)
                # Don't retry client errors (4xx)
                if e.response.status_code in self.NON_RETRYABLE_STATUS_CODES:
                    log_query_event(
                        event="query_failed",
                        target_service=self._service_name,
                        method=method,
                        path=path,
                        status_code=e.response.status_code,
                        error=f"http_status_{e.response.status_code}",
                        duration_ms=duration_ms,
                        attempt=attempt + 1,
                    )
                    logger.warning(
                        "Downstream error",
                        service=self._service_name,
                        status_code=e.response.status_code,
                        detail=e.response.text,
                    )
                    raise _status_code_to_error(
                        e.response.status_code,
                        self._service_name,
                        None,
                    ) from e

                logger.warning(
                    "Downstream error",
                    service=self._service_name,
                    status_code=e.response.status_code,
                    detail=e.response.text,
                )
                last_error = _status_code_to_error(
                    e.response.status_code,
                    self._service_name,
                    None,
                )
                log_query_event(
                    event="query_failed",
                    target_service=self._service_name,
                    method=method,
                    path=path,
                    status_code=e.response.status_code,
                    error=f"http_status_{e.response.status_code}",
                    duration_ms=duration_ms,
                    attempt=attempt + 1,
                )
                logger.warning(
                    "Service returned error status",
                    service=self._service_name,
                    method=method,
                    path=path,
                    status_code=e.response.status_code,
                    attempt=attempt + 1,
                )

            # Retry with exponential backoff
            if attempt < self._max_retries:
                delay = self._retry_backoff_factor * (2 ** attempt)
                logger.debug(
                    "Retrying service request",
                    service=self._service_name,
                    delay=delay,
                    next_attempt=attempt + 2,
                )
                await asyncio.sleep(delay)

        # All retries exhausted
        if last_error:
            raise last_error

        # Shouldn't reach here, but just in case
        raise ServiceClientError(
            f"Request failed after {self._max_retries} retries",
            self._service_name,
        )

    async def get(
        self,
        path: str,
        *,
        tenant_id: UUID | str | None = None,
        user_id: UUID | str | None = None,
        params: Mapping[str, Any] | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> Any:
        """Make GET request.

        Args:
            path: Request path
            tenant_id: Tenant ID for multi-tenancy
            user_id: User ID for context
            params: Query parameters
            headers: Additional headers

        Returns:
            Response JSON data
        """
        return await self._request(
            "GET",
            path,
            tenant_id=tenant_id,
            user_id=user_id,
            params=params,
            headers=headers,
        )

    async def post(
        self,
        path: str,
        *,
        tenant_id: UUID | str | None = None,
        user_id: UUID | str | None = None,
        json_data: Mapping[str, Any] | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> Any:
        """Make POST request.

        Args:
            path: Request path
            tenant_id: Tenant ID for multi-tenancy
            user_id: User ID for context
            json_data: JSON body data
            headers: Additional headers

        Returns:
            Response JSON data
        """
        return await self._request(
            "POST",
            path,
            tenant_id=tenant_id,
            user_id=user_id,
            json_data=json_data,
            headers=headers,
        )

    async def put(
        self,
        path: str,
        *,
        tenant_id: UUID | str | None = None,
        user_id: UUID | str | None = None,
        json_data: Mapping[str, Any] | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> Any:
        """Make PUT request.

        Args:
            path: Request path
            tenant_id: Tenant ID for multi-tenancy
            user_id: User ID for context
            json_data: JSON body data
            headers: Additional headers

        Returns:
            Response JSON data
        """
        return await self._request(
            "PUT",
            path,
            tenant_id=tenant_id,
            user_id=user_id,
            json_data=json_data,
            headers=headers,
        )

    async def patch(
        self,
        path: str,
        *,
        tenant_id: UUID | str | None = None,
        user_id: UUID | str | None = None,
        json_data: Mapping[str, Any] | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> Any:
        """Make PATCH request.

        Args:
            path: Request path
            tenant_id: Tenant ID for multi-tenancy
            user_id: User ID for context
            json_data: JSON body data
            headers: Additional headers

        Returns:
            Response JSON data
        """
        return await self._request(
            "PATCH",
            path,
            tenant_id=tenant_id,
            user_id=user_id,
            json_data=json_data,
            headers=headers,
        )

    async def delete(
        self,
        path: str,
        *,
        tenant_id: UUID | str | None = None,
        user_id: UUID | str | None = None,
        params: Mapping[str, Any] | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> Any:
        """Make DELETE request.

        Args:
            path: Request path
            tenant_id: Tenant ID for multi-tenancy
            user_id: User ID for context
            params: Query parameters
            headers: Additional headers

        Returns:
            Response JSON data
        """
        return await self._request(
            "DELETE",
            path,
            tenant_id=tenant_id,
            user_id=user_id,
            params=params,
            headers=headers,
        )

    def _handle_response(self, response: httpx.Response) -> Any:
        """Handle HTTP response.

        Args:
            response: HTTP response

        Returns:
            Response JSON data

        Raises:
            ServiceClientError: On error status code
        """
        if response.status_code >= 400:
            response.raise_for_status()

        # Return None for 204 No Content
        if response.status_code == 204:
            return None

        # Parse JSON response
        return response.json()


__all__ = [
    "BaseServiceClient",
    "ServiceClientError",
    "ServiceUnavailableError",
    "ServiceTimeoutError",
    "BadRequestError",
    "NotFoundError",
    "UnauthorizedError",
    "ForbiddenError",
    "ConflictError",
    "UnprocessableEntityError",
    "InternalServiceError",
]

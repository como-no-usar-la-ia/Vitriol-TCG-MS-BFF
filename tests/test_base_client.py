"""Tests for base service client."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from httpx import HTTPStatusError, NetworkError, Response, TimeoutException

from bff_service.services.base_client import (
    BadRequestError,
    BaseServiceClient,
    ConflictError,
    ForbiddenError,
    InternalServiceError,
    ServiceClientError,
    ServiceTimeoutError,
    ServiceUnavailableError,
    UnprocessableEntityError,
    _status_code_to_error,
)
from bff_service.services.base_client import (
    NotFoundError as ServiceNotFoundError,
)
from bff_service.services.base_client import (
    UnauthorizedError as ServiceUnauthorizedError,
)


@pytest.fixture
def base_client() -> BaseServiceClient:
    """Create a base service client."""
    return BaseServiceClient(
        base_url="http://test-service",
        service_name="test",
    )


@pytest.fixture
def mock_response() -> MagicMock:
    """Create a mock HTTP response."""
    response = MagicMock(spec=Response)
    response.status_code = 200
    response.headers = {"content-type": "application/json"}
    return response


class TestStatusToError:
    """Test status code to error conversion."""

    def test_400_bad_request(self) -> None:
        """Test 400 status code converts to BadRequestError."""
        error = _status_code_to_error(400, "test", "Invalid input")
        assert isinstance(error, BadRequestError)
        assert error.status_code == 400

    def test_401_unauthorized(self) -> None:
        """Test 401 status code converts to UnauthorizedError."""
        error = _status_code_to_error(401, "test", "Not authenticated")
        assert isinstance(error, ServiceUnauthorizedError)
        assert error.status_code == 401

    def test_403_forbidden(self) -> None:
        """Test 403 status code converts to ForbiddenError."""
        error = _status_code_to_error(403, "test", "Access denied")
        assert isinstance(error, ForbiddenError)
        assert error.status_code == 403

    def test_404_not_found(self) -> None:
        """Test 404 status code converts to NotFoundError."""
        error = _status_code_to_error(404, "test", "Resource not found")
        assert isinstance(error, ServiceNotFoundError)
        assert error.status_code == 404

    def test_409_conflict(self) -> None:
        """Test 409 status code converts to ConflictError."""
        error = _status_code_to_error(409, "test", "Resource already exists")
        assert isinstance(error, ConflictError)
        assert error.status_code == 409

    def test_422_unprocessable_entity(self) -> None:
        """Test 422 status code converts to UnprocessableEntityError."""
        error = _status_code_to_error(422, "test", "Validation error")
        assert isinstance(error, UnprocessableEntityError)
        assert error.status_code == 422

    def test_500_internal_error(self) -> None:
        """Test 500 status code converts to InternalServiceError."""
        error = _status_code_to_error(500, "test", "Server error")
        assert isinstance(error, InternalServiceError)
        assert error.status_code == 500

    def test_unknown_status_code(self) -> None:
        """Test unknown status code converts to generic ServiceClientError."""
        error = _status_code_to_error(418, "test", "I'm a teapot")
        assert isinstance(error, ServiceClientError)
        assert error.status_code == 418


class TestBaseServiceClient:
    """Test base service client."""

    # ========================================================================
    # Initialization
    # ========================================================================

    def test_init(self) -> None:
        """Test client initialization."""
        client = BaseServiceClient(
            base_url="http://test",
            service_name="test",
            timeout=10.0,
        )

        assert client._base_url == "http://test"
        assert client._service_name == "test"
        assert client._timeout == 10.0

    def test_base_url_trailing_slash_removed(self) -> None:
        """Test trailing slash is removed from base URL."""
        client = BaseServiceClient(
            base_url="http://test/",
            service_name="test",
        )

        assert client._base_url == "http://test"

    # ========================================================================
    # Client Lifecycle
    # ========================================================================

    @pytest.mark.asyncio
    async def test_get_client_creates_client(
        self, base_client: BaseServiceClient
    ) -> None:
        """Test that _get_client creates a new client."""
        assert base_client._client is None

        client = await base_client._get_client()

        assert client is not None
        assert base_client._client is client

    @pytest.mark.asyncio
    async def test_close_client(self, base_client: BaseServiceClient) -> None:
        """Test closing the HTTP client."""
        mock_client = AsyncMock()
        base_client._client = mock_client

        await base_client.close()

        mock_client.aclose.assert_called_once()
        assert base_client._client is None

    @pytest.mark.asyncio
    async def test_close_client_when_none(
        self, base_client: BaseServiceClient
    ) -> None:
        """Test closing when client is None doesn't error."""
        base_client._client = None

        await base_client.close()

        assert base_client._client is None

    # ========================================================================
    # Build Headers
    # ========================================================================

    def test_build_headers_default(
        self, base_client: BaseServiceClient
    ) -> None:
        """Test building default headers."""
        headers = base_client._build_headers()

        assert headers["Content-Type"] == "application/json"
        assert headers["User-Agent"] == "mtcg-bff/1.0"
        assert "X-Tenant-ID" not in headers
        assert "X-User-ID" not in headers

    def test_build_headers_with_context(
        self, base_client: BaseServiceClient
    ) -> None:
        """Test building headers with tenant and user context."""
        headers = base_client._build_headers(
            tenant_id="tenant-123",
            user_id="user-456",
        )

        assert headers["X-Tenant-ID"] == "tenant-123"
        assert headers["X-User-ID"] == "user-456"

    def test_build_headers_with_additional(
        self, base_client: BaseServiceClient
    ) -> None:
        """Test building headers with additional headers."""
        headers = base_client._build_headers(
            additional_headers={"X-Custom": "value"},
        )

        assert headers["X-Custom"] == "value"

    def test_build_headers_incluye_x_internal_token(
        self, base_client: BaseServiceClient
    ) -> None:
        """El shared secret configurado viaja como X-Internal-Token (VIT-88)."""
        mock_settings = MagicMock()
        mock_settings.internal_api_secret = "shared-secret"

        with patch(
            "bff_service.services.base_client.get_settings",
            return_value=mock_settings,
        ):
            headers = base_client._build_headers()

        assert headers["X-Internal-Token"] == "shared-secret"

    def test_build_headers_omite_x_internal_token_si_vacio(
        self, base_client: BaseServiceClient
    ) -> None:
        """Sin secret (modo dev) no se envía el header."""
        mock_settings = MagicMock()
        mock_settings.internal_api_secret = ""

        with patch(
            "bff_service.services.base_client.get_settings",
            return_value=mock_settings,
        ):
            headers = base_client._build_headers()

        assert "X-Internal-Token" not in headers

    # ========================================================================
    # HTTP Methods
    # ========================================================================

    @pytest.mark.asyncio
    async def test_get_success(
        self, base_client: BaseServiceClient, mock_response: MagicMock
    ) -> None:
        """Test successful GET request."""
        mock_response.json.return_value = {"result": "success"}
        mock_client = AsyncMock()
        mock_client.request.return_value = mock_response

        with patch.object(base_client, "_get_client", return_value=mock_client):
            result = await base_client.get("/test")

            assert result == {"result": "success"}
            mock_client.request.assert_called_once()

    @pytest.mark.asyncio
    async def test_post_success(
        self, base_client: BaseServiceClient, mock_response: MagicMock
    ) -> None:
        """Test successful POST request."""
        mock_response.json.return_value = {"id": "123"}
        mock_client = AsyncMock()
        mock_client.request.return_value = mock_response

        with patch.object(base_client, "_get_client", return_value=mock_client):
            result = await base_client.post("/test", json_data={"name": "test"})

            assert result == {"id": "123"}

    @pytest.mark.asyncio
    async def test_put_success(
        self, base_client: BaseServiceClient, mock_response: MagicMock
    ) -> None:
        """Test successful PUT request."""
        mock_response.json.return_value = {"updated": True}
        mock_client = AsyncMock()
        mock_client.request.return_value = mock_response

        with patch.object(base_client, "_get_client", return_value=mock_client):
            result = await base_client.put("/test/123", json_data={"name": "updated"})

            assert result == {"updated": True}

    @pytest.mark.asyncio
    async def test_patch_success(
        self, base_client: BaseServiceClient, mock_response: MagicMock
    ) -> None:
        """Test successful PATCH request."""
        mock_response.json.return_value = {"patched": True}
        mock_client = AsyncMock()
        mock_client.request.return_value = mock_response

        with patch.object(base_client, "_get_client", return_value=mock_client):
            result = await base_client.patch("/test/123", json_data={"status": "active"})

            assert result == {"patched": True}

    @pytest.mark.asyncio
    async def test_delete_success(
        self, base_client: BaseServiceClient, mock_response: MagicMock
    ) -> None:
        """Test successful DELETE request."""
        mock_response.json.return_value = {"deleted": True}
        mock_client = AsyncMock()
        mock_client.request.return_value = mock_response

        with patch.object(base_client, "_get_client", return_value=mock_client):
            result = await base_client.delete("/test/123")

            assert result == {"deleted": True}

    @pytest.mark.asyncio
    async def test_delete_204_no_content(
        self, base_client: BaseServiceClient, mock_response: MagicMock
    ) -> None:
        """Test DELETE with 204 No Content returns None."""
        mock_response.status_code = 204
        mock_client = AsyncMock()
        mock_client.request.return_value = mock_response

        with patch.object(base_client, "_get_client", return_value=mock_client):
            result = await base_client.delete("/test/123")

            assert result is None

    # ========================================================================
    # Error Handling
    # ========================================================================

    @pytest.mark.asyncio
    async def test_timeout_raises_service_timeout_error(
        self, base_client: BaseServiceClient
    ) -> None:
        """Test timeout is converted to ServiceTimeoutError."""
        mock_client = AsyncMock()
        mock_client.request.side_effect = TimeoutException("Request timeout")

        with patch.object(base_client, "_get_client", return_value=mock_client):
            with pytest.raises(ServiceTimeoutError) as exc_info:
                await base_client.get("/test")

            assert exc_info.value.service == "test"
            assert "timeout" in str(exc_info.value).lower()

    @pytest.mark.asyncio
    async def test_network_error_raises_service_unavailable_error(
        self, base_client: BaseServiceClient
    ) -> None:
        """Test network error is converted to ServiceUnavailableError."""
        mock_client = AsyncMock()
        mock_client.request.side_effect = NetworkError("Connection error")

        with patch.object(base_client, "_get_client", return_value=mock_client):
            with pytest.raises(ServiceUnavailableError) as exc_info:
                await base_client.get("/test")

            assert exc_info.value.service == "test"

    @pytest.mark.asyncio
    async def test_400_raises_bad_request_error(
        self, base_client: BaseServiceClient, mock_response: MagicMock
    ) -> None:
        """Test 400 status raises BadRequestError."""
        mock_response.status_code = 400
        mock_response.text = "Invalid input"

        mock_client = AsyncMock()
        mock_client.request.side_effect = HTTPStatusError(
            "Bad Request", request=MagicMock(), response=mock_response
        )

        with patch.object(base_client, "_get_client", return_value=mock_client):
            with pytest.raises(BadRequestError) as exc_info:
                await base_client.get("/test")

            assert exc_info.value.status_code == 400

    @pytest.mark.asyncio
    async def test_404_raises_not_found_error(
        self, base_client: BaseServiceClient, mock_response: MagicMock
    ) -> None:
        """Test 404 status raises NotFoundError."""
        mock_response.status_code = 404
        mock_response.text = "Not found"

        mock_client = AsyncMock()
        mock_client.request.side_effect = HTTPStatusError(
            "Not Found", request=MagicMock(), response=mock_response
        )

        with patch.object(base_client, "_get_client", return_value=mock_client):
            with pytest.raises(ServiceNotFoundError):
                await base_client.get("/test")

    @pytest.mark.asyncio
    async def test_500_raises_internal_service_error(
        self, base_client: BaseServiceClient, mock_response: MagicMock
    ) -> None:
        """Test 500 status raises InternalServiceError."""
        mock_response.status_code = 500
        mock_response.text = "Internal error"

        mock_client = AsyncMock()
        mock_client.request.side_effect = HTTPStatusError(
            "Server Error", request=MagicMock(), response=mock_response
        )

        with patch.object(base_client, "_get_client", return_value=mock_client):
            with pytest.raises(InternalServiceError):
                await base_client.get("/test")

    # ========================================================================
    # Retry Logic
    # ========================================================================

    @pytest.mark.asyncio
    async def test_retry_on_timeout(
        self, base_client: BaseServiceClient
    ) -> None:
        """Test that client retries on timeout."""
        mock_client = AsyncMock()

        # First call times out, second succeeds
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {"result": "success"}

        mock_client.request.side_effect = [
            TimeoutException("Timeout"),
            mock_response,
        ]

        with patch.object(base_client, "_get_client", return_value=mock_client):
            result = await base_client.get("/test")

            assert result == {"result": "success"}
            assert mock_client.request.call_count == 2

    @pytest.mark.asyncio
    async def test_no_retry_on_400(
        self, base_client: BaseServiceClient, mock_response: MagicMock
    ) -> None:
        """Test that 4xx errors are not retried."""
        mock_response.status_code = 400
        mock_response.text = "Bad request"

        mock_client = AsyncMock()
        mock_client.request.side_effect = HTTPStatusError(
            "Bad Request", request=MagicMock(), response=mock_response
        )

        with patch.object(base_client, "_get_client", return_value=mock_client):
            with pytest.raises(BadRequestError):
                await base_client.get("/test")

            # Should only be called once (no retry)
            assert mock_client.request.call_count == 1

    @pytest.mark.asyncio
    async def test_retry_exhausted(self, base_client: BaseServiceClient) -> None:
        """Test that retries are exhausted after max attempts."""
        mock_client = AsyncMock()
        mock_client.request.side_effect = TimeoutException("Timeout")

        with patch.object(base_client, "_get_client", return_value=mock_client):
            with pytest.raises(ServiceTimeoutError):
                await base_client.get("/test")

            # Should be called max_retries + 1 times
            assert mock_client.request.call_count == 4

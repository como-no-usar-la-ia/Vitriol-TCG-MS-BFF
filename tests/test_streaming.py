"""Tests for streaming functionality."""

from collections.abc import AsyncGenerator
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from bff_service.api.dependencies import CurrentUser
from bff_service.api.streaming import (
    stream_from_paginated,
    stream_ndjson,
    stream_sse,
)
from bff_service.api.routes.library import router as library_router


# Helper to collect streaming response content
async def collect_streaming_response(response):
    """Collect all chunks from a streaming response."""
    content = []
    async for chunk in response.body_iterator:
        if isinstance(chunk, str):
            content.append(chunk)
        else:
            content.append(chunk.decode())
    return "".join(content)


# ================================================================================
# Fixtures
# ================================================================================


@pytest.fixture
def mock_user() -> CurrentUser:
    """Create a mock authenticated user."""
    return CurrentUser(
        user_id=UUID("00000000-0000-0000-0000-000000000001"),
        tenant_id=UUID("00000000-0000-0000-0000-000000000001"),
        email="test@example.com",
        role="user",
    )


@pytest.fixture
def app_with_auth(mock_user: CurrentUser) -> FastAPI:
    """Create test app with library routes and auth."""
    from fastapi import Depends
    from bff_service.api.dependencies import get_current_user

    app = FastAPI()

    # Mock auth dependency
    async def mock_get_current_user():
        return mock_user

    app.dependency_overrides[get_current_user] = mock_get_current_user
    app.include_router(library_router, prefix="/api/v1")

    return app


# ================================================================================
# Streaming Utilities Tests
# ================================================================================


class TestStreamNdjson:
    """Tests for stream_ndjson utility."""

    @pytest.mark.asyncio
    async def test_stream_ndjson_single_item(self) -> None:
        """Test streaming single NDJSON item."""
        async def item_generator():
            yield {"id": "1", "name": "Item 1"}

        response = stream_ndjson(item_generator())

        assert response.media_type == "application/x-ndjson"
        assert "Cache-Control" in response.headers
        assert response.headers["Cache-Control"] == "no-cache"

        # Verify content
        text = await collect_streaming_response(response)
        assert '{"id": "1", "name": "Item 1"}\n' == text

    @pytest.mark.asyncio
    async def test_stream_ndjson_multiple_items(self) -> None:
        """Test streaming multiple NDJSON items."""
        async def item_generator():
            yield {"id": "1", "name": "Item 1"}
            yield {"id": "2", "name": "Item 2"}
            yield {"id": "3", "name": "Item 3"}

        response = stream_ndjson(item_generator())

        text = await collect_streaming_response(response)
        lines = text.strip().split("\n")

        assert len(lines) == 3
        assert '"id": "1"' in lines[0]
        assert '"id": "2"' in lines[1]
        assert '"id": "3"' in lines[2]

    @pytest.mark.asyncio
    async def test_stream_ndjson_empty(self) -> None:
        """Test streaming empty NDJSON."""
        async def item_generator():
            return
            yield  # pylint: disable=unreachable

        response = stream_ndjson(item_generator())

        text = await collect_streaming_response(response)
        assert text == ""


class TestStreamSse:
    """Tests for stream_sse utility."""

    @pytest.mark.asyncio
    async def test_stream_sse_single_item(self) -> None:
        """Test streaming single SSE item."""
        async def item_generator():
            yield {"id": "1", "name": "Item 1"}

        response = stream_sse(item_generator(), event_type="message")

        assert response.media_type == "text/event-stream"
        assert "Cache-Control" in response.headers
        assert "Connection" in response.headers

        # Verify content
        text = await collect_streaming_response(response)
        assert "event: message" in text
        assert 'data: {"id": "1", "name": "Item 1"}' in text

    @pytest.mark.asyncio
    async def test_stream_sse_custom_event_type(self) -> None:
        """Test streaming SSE with custom event type."""
        async def item_generator():
            yield {"id": "1", "name": "Item 1"}

        response = stream_sse(item_generator(), event_type="item")

        text = await collect_streaming_response(response)
        assert "event: item" in text

    @pytest.mark.asyncio
    async def test_stream_sse_multiple_items(self) -> None:
        """Test streaming multiple SSE items."""
        async def item_generator():
            yield {"id": "1", "name": "Item 1"}
            yield {"id": "2", "name": "Item 2"}

        response = stream_sse(item_generator())

        text = await collect_streaming_response(response)
        assert text.count("event: message") == 2
        assert text.count("data:") == 2


class TestStreamFromPaginated:
    """Tests for stream_from_paginated utility."""

    @pytest.mark.asyncio
    async def test_stream_from_paginated_single_page(self) -> None:
        """Test streaming from single page."""
        async def fetch_page(**kwargs):
            return {
                "items": [
                    {"id": "1", "name": "Item 1"},
                    {"id": "2", "name": "Item 2"},
                ],
                "total": 2,
            }

        items = []
        async for item in stream_from_paginated(fetch_page, page_size=100):
            items.append(item)

        assert len(items) == 2
        assert items[0]["id"] == "1"
        assert items[1]["id"] == "2"

    @pytest.mark.asyncio
    async def test_stream_from_paginated_multiple_pages(self) -> None:
        """Test streaming from multiple pages."""
        page_count = 0

        async def fetch_page(**kwargs):
            nonlocal page_count
            page_count += 1

            if page_count == 1:
                return {
                    "items": [{"id": "1"}, {"id": "2"}],
                    "total": 5,
                }
            elif page_count == 2:
                return {
                    "items": [{"id": "3"}, {"id": "4"}],
                    "total": 5,
                }
            else:
                return {
                    "items": [{"id": "5"}],
                    "total": 5,
                }

        items = []
        async for item in stream_from_paginated(fetch_page, page_size=2):
            items.append(item)

        assert len(items) == 5
        assert items[0]["id"] == "1"
        assert items[4]["id"] == "5"

    @pytest.mark.asyncio
    async def test_stream_from_paginated_no_total(self) -> None:
        """Test streaming without total count (stops when page < page_size)."""
        page_count = 0

        async def fetch_page(**kwargs):
            nonlocal page_count
            page_count += 1

            if page_count == 1:
                return {
                    "items": [{"id": "1"}, {"id": "2"}],
                }
            elif page_count == 2:
                return {
                    "items": [{"id": "3"}],
                }
            else:
                return {"items": []}

        items = []
        async for item in stream_from_paginated(fetch_page, page_size=2):
            items.append(item)

        assert len(items) == 3
        assert items[0]["id"] == "1"
        assert items[2]["id"] == "3"

    @pytest.mark.asyncio
    async def test_stream_from_paginated_empty_first_page(self) -> None:
        """Test streaming with empty first page."""
        async def fetch_page(**kwargs):
            return {"items": [], "total": 0}

        items = []
        async for item in stream_from_paginated(fetch_page):
            items.append(item)

        assert len(items) == 0

    @pytest.mark.asyncio
    async def test_stream_from_paginated_with_kwargs(self) -> None:
        """Test streaming with additional kwargs."""
        received_kwargs = {}

        async def fetch_page(**kwargs):
            received_kwargs.update(kwargs)
            return {
                "items": [{"id": "1"}],
                "total": 1,
            }

        items = []
        async for item in stream_from_paginated(
            fetch_page,
            page_size=50,
            tenant_id="tenant123",
            user_id="user456",
        ):
            items.append(item)

        assert len(items) == 1
        # Note: page_size is used internally to set limit, not passed directly
        assert received_kwargs.get("tenant_id") == "tenant123"
        assert received_kwargs.get("user_id") == "user456"
        assert received_kwargs.get("limit") == 50


class TestStreamLibraryItemsEndpoint:
    """Tests for GET /api/v1/library/items/stream endpoint."""

    @pytest.mark.asyncio
    async def test_stream_library_items_validation(
        self, app_with_auth: FastAPI
    ) -> None:
        """Test streaming rejects invalid format parameter."""
        from httpx import ASGITransport, AsyncClient as HttpxAsyncClient

        transport = ASGITransport(app=app_with_auth)
        async with HttpxAsyncClient(
            transport=transport, base_url="http://test"
        ) as client:
            response = await client.get(
                "/api/v1/library/items/stream",
                params={"format": "invalid"},
            )
            assert response.status_code == 422

    @pytest.mark.asyncio
    async def test_stream_library_items_ndjson(
        self, app_with_auth: FastAPI
    ) -> None:
        """Test streaming library items as NDJSON."""
        from httpx import ASGITransport, AsyncClient as HttpxAsyncClient

        mock_client = AsyncMock()

        async def mock_stream_items(**kwargs):
            yield {"id": "item1", "card_name": "Lightning Bolt"}
            yield {"id": "item2", "card_name": "Black Lotus"}

        mock_client.stream_items = mock_stream_items
        mock_client.close = AsyncMock()

        mock_settings = MagicMock()
        mock_settings.streaming_enabled = True

        with (
            patch(
                "bff_service.api.routes.library.LibraryServiceClient",
                return_value=mock_client,
            ),
            patch(
                "bff_service.api.routes.library.get_settings",
                return_value=mock_settings,
            ),
        ):
            transport = ASGITransport(app=app_with_auth)
            async with HttpxAsyncClient(
                transport=transport, base_url="http://test"
            ) as client:
                response = await client.get(
                    "/api/v1/library/items/stream",
                    params={"format": "ndjson"},
                )

                assert response.status_code == 200
                assert response.headers["content-type"] == "application/x-ndjson"

                lines = [
                    line
                    for line in response.text.strip().split("\n")
                    if line.strip()
                ]
                assert len(lines) == 2
                assert '"item1"' in lines[0]
                assert '"item2"' in lines[1]

    @pytest.mark.asyncio
    async def test_stream_library_items_sse(
        self, app_with_auth: FastAPI
    ) -> None:
        """Test streaming library items as SSE."""
        from httpx import ASGITransport, AsyncClient as HttpxAsyncClient

        mock_client = AsyncMock()

        async def mock_stream_items(**kwargs):
            yield {"id": "item1", "card_name": "Forest"}

        mock_client.stream_items = mock_stream_items
        mock_client.close = AsyncMock()

        mock_settings = MagicMock()
        mock_settings.streaming_enabled = True

        with (
            patch(
                "bff_service.api.routes.library.LibraryServiceClient",
                return_value=mock_client,
            ),
            patch(
                "bff_service.api.routes.library.get_settings",
                return_value=mock_settings,
            ),
        ):
            transport = ASGITransport(app=app_with_auth)
            async with HttpxAsyncClient(
                transport=transport, base_url="http://test"
            ) as client:
                response = await client.get(
                    "/api/v1/library/items/stream",
                    params={"format": "sse"},
                )

                assert response.status_code == 200
                assert "text/event-stream" in response.headers["content-type"]
                assert "event: item" in response.text
                assert '"item1"' in response.text

    @pytest.mark.asyncio
    async def test_stream_library_items_with_filters(
        self, app_with_auth: FastAPI
    ) -> None:
        """Test streaming library items with filters."""
        from httpx import ASGITransport, AsyncClient as HttpxAsyncClient

        received_kwargs = {}
        mock_client = AsyncMock()

        async def mock_stream_items(**kwargs):
            received_kwargs.update(kwargs)
            yield {"id": "filtered1", "card_name": "Lightning Bolt"}

        mock_client.stream_items = mock_stream_items
        mock_client.close = AsyncMock()

        mock_settings = MagicMock()
        mock_settings.streaming_enabled = True

        with (
            patch(
                "bff_service.api.routes.library.LibraryServiceClient",
                return_value=mock_client,
            ),
            patch(
                "bff_service.api.routes.library.get_settings",
                return_value=mock_settings,
            ),
        ):
            transport = ASGITransport(app=app_with_auth)
            async with HttpxAsyncClient(
                transport=transport, base_url="http://test"
            ) as client:
                response = await client.get(
                    "/api/v1/library/items/stream",
                    params={
                        "format": "ndjson",
                        "search": "Lightning",
                        "set_code": "LEA",
                        "condition": "near_mint",
                    },
                )

                assert response.status_code == 200
                assert '"filtered1"' in response.text
                assert received_kwargs.get("search") == "Lightning"
                assert received_kwargs.get("set_code") == "LEA"
                assert received_kwargs.get("condition") == "near_mint"

    @pytest.mark.asyncio
    async def test_stream_library_items_invalid_format(self) -> None:
        """Test streaming with invalid format parameter."""
        # This test verifies that the schema validation works
        # by checking that invalid format values are rejected
        from pydantic import ValidationError, BaseModel, Field

        class TestFormat(BaseModel):
            format: str = Field(pattern="^(ndjson|sse)$")

        # Valid formats should work
        assert TestFormat(format="ndjson")
        assert TestFormat(format="sse")

        # Invalid format should raise validation error
        try:
            TestFormat(format="invalid")
            assert False, "Should have raised ValidationError"
        except ValidationError:
            assert True  # Expected - validation works


# ================================================================================
# Library Client Stream Tests
# ================================================================================


class TestLibraryClientStreamItems:
    """Tests for LibraryServiceClient.stream_items method."""

    @pytest.mark.asyncio
    async def test_stream_items_single_page(self) -> None:
        """Test streaming items from single page."""
        from bff_service.services.library_client import LibraryServiceClient

        client = LibraryServiceClient()

        async def mock_list_items(**kwargs):
            return {
                "items": [
                    {"id": "item1", "card_name": "Card 1"},
                    {"id": "item2", "card_name": "Card 2"},
                ],
                "total": 2,
            }

        with patch.object(client, "list_items", side_effect=mock_list_items):
            items = []
            async for item in client.stream_items(
                tenant_id=str(uuid4()),
                user_id=str(uuid4()),
            ):
                items.append(item)

            assert len(items) == 2

    @pytest.mark.asyncio
    async def test_stream_items_multiple_pages(self) -> None:
        """Test streaming items from multiple pages."""
        from bff_service.services.library_client import LibraryServiceClient

        client = LibraryServiceClient()

        page_count = 0

        async def mock_list_items(**kwargs):
            nonlocal page_count
            page_count += 1

            if page_count == 1:
                return {
                    "items": [{"id": "item1"}],
                    "total": 3,
                }
            elif page_count == 2:
                return {
                    "items": [{"id": "item2"}],
                    "total": 3,
                }
            else:
                return {
                    "items": [{"id": "item3"}],
                    "total": 3,
                }

        with patch.object(client, "list_items", side_effect=mock_list_items):
            items = []
            async for item in client.stream_items(
                tenant_id=str(uuid4()),
                user_id=str(uuid4()),
                page_size=1,
            ):
                items.append(item)

            assert len(items) == 3

    @pytest.mark.asyncio
    async def test_stream_items_with_filters(self) -> None:
        """Test streaming items with filters."""
        from bff_service.services.library_client import LibraryServiceClient

        client = LibraryServiceClient()

        received_filters = {}

        async def mock_list_items(**kwargs):
            received_filters.update(kwargs)
            return {
                "items": [{"id": "item1"}],
                "total": 1,
            }

        with patch.object(client, "list_items", side_effect=mock_list_items):
            items = []
            async for item in client.stream_items(
                tenant_id="tenant123",
                user_id="user456",
                search="Lightning",
                set_code="LEA",
                page_size=50,
            ):
                items.append(item)

            assert len(items) == 1
            assert received_filters.get("search") == "Lightning"
            assert received_filters.get("set_code") == "LEA"
            # page_size is used to set limit, not passed directly
            assert received_filters.get("limit") == 50

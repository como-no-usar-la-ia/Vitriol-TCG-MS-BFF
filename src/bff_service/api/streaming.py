"""Streaming utilities for BFF API Gateway.

Provides utilities for streaming large datasets using NDJSON or SSE formats.
"""

import json
from collections.abc import AsyncGenerator
from typing import Any

from fastapi.responses import Response, StreamingResponse


async def _ndjson_generator(
    data_generator: AsyncGenerator[dict, None],
) -> AsyncGenerator[str, None]:
    """Generate NDJSON (Newline-Delimited JSON) formatted data.

    Args:
        data_generator: Async generator yielding data items

    Yields:
        JSON strings followed by newlines
    """
    async for item in data_generator:
        yield json.dumps(item) + "\n"


async def _sse_generator(
    data_generator: AsyncGenerator[dict, None],
    event_type: str = "message",
) -> AsyncGenerator[str, None]:
    """Generate Server-Sent Events (SSE) formatted data.

    Args:
        data_generator: Async generator yielding data items
        event_type: SSE event type (default: "message")

    Yields:
        SSE formatted strings with event and data fields
    """
    async for item in data_generator:
        yield f"event: {event_type}\n"
        yield f"data: {json.dumps(item)}\n\n"


def stream_ndjson(
    data_generator: AsyncGenerator[dict, None],
) -> StreamingResponse:
    """Stream data as NDJSON (Newline-Delimited JSON).

    NDJSON format is simpler than SSE and works well with existing pagination.
    Each line is a complete JSON object that can be parsed independently.

    **Format:**
    ```json
    {"id": "1", "name": "Item 1"}
    {"id": "2", "name": "Item 2"}
    {"id": "3", "name": "Item 3"}
    ```

    **Client Usage:**
    ```javascript
    const response = await fetch('/api/v1/library/items/stream?format=ndjson');
    const reader = response.body.getReader();
    const decoder = new TextDecoder();

    while (true) {
        const { done, value } = await reader.read();
        if (done) break;

        const text = decoder.decode(value);
        const lines = text.split('\n').filter(line => line.trim());

        for (const line of lines) {
            const item = JSON.parse(line);
            console.log(item);
        }
    }
    ```

    Args:
        data_generator: Async generator yielding data items as dicts

    Returns:
        StreamingResponse with NDJSON content type
    """
    return StreamingResponse(
        _ndjson_generator(data_generator),
        media_type="application/x-ndjson",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",  # Disable nginx buffering
        },
    )


def stream_sse(
    data_generator: AsyncGenerator[dict, None],
    event_type: str = "message",
) -> StreamingResponse:
    """Stream data as Server-Sent Events (SSE).

    SSE is a standard for server-to-client streaming with built-in
    reconnection support and event metadata.

    **Format:**
    ```
    event: message
    data: {"id": "1", "name": "Item 1"}

    event: message
    data: {"id": "2", "name": "Item 2"}
    ```

    **Client Usage:**
    ```javascript
    const eventSource = new EventSource('/api/v1/library/items/stream?format=sse');

    eventSource.addEventListener('message', (event) => {
        const item = JSON.parse(event.data);
        console.log(item);
    });

    eventSource.addEventListener('error', (error) => {
        console.error('SSE error:', error);
    });

    // Close when done
    eventSource.close();
    ```

    Args:
        data_generator: Async generator yielding data items as dicts
        event_type: SSE event type (default: "message")

    Returns:
        StreamingResponse with SSE content type
    """
    return StreamingResponse(
        _sse_generator(data_generator, event_type),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",  # Disable nginx buffering
        },
    )


async def stream_from_paginated(
    fetch_page: callable,
    page_size: int = 100,
    **fetch_kwargs,
) -> AsyncGenerator[dict, None]:
    """Stream items from a paginated API endpoint.

    This utility handles pagination automatically, fetching pages
    and yielding individual items as they become available.

    Args:
        fetch_page: Async function that fetches a page.
                   Should accept (page, limit, **kwargs) and return
                   a dict with "items" key and optionally "total" key.
        page_size: Number of items per page
        **fetch_kwargs: Additional arguments to pass to fetch_page

    Yields:
        Individual items from paginated results

    Example:
        ```python
        async def fetch_library_page(page=1, limit=100, tenant_id="", user_id=""):
            return await library_client.list_items(
                page=page, limit=limit, tenant_id=tenant_id, user_id=user_id
            )

        async for item in stream_from_paginated(
            fetch_page,
            page_size=100,
            tenant_id=tenant_id,
            user_id=user_id,
        ):
            yield item
        ```
    """
    page = 1
    items_yielded = 0

    while True:
        # Fetch next page
        page_data = await fetch_page(page=page, limit=page_size, **fetch_kwargs)

        # Handle different response formats
        if isinstance(page_data, dict):
            items = page_data.get("items", [])
        elif isinstance(page_data, list):
            items = page_data
        else:
            break  # Unexpected format, stop streaming

        # Stop if no more items
        if not items:
            break

        # Yield each item
        for item in items:
            yield item
            items_yielded += 1

        # Check if we've fetched all items
        # (if total is provided and we've reached it)
        if isinstance(page_data, dict):
            total = page_data.get("total")
            if total is not None and items_yielded >= total:
                break

        # If we got fewer items than page_size, we're done
        if len(items) < page_size:
            break

        page += 1


__all__ = [
    "stream_ndjson",
    "stream_sse",
    "stream_from_paginated",
]

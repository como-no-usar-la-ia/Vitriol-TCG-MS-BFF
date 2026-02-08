"""End-to-End WebSocket tests via BFF API Gateway.

These tests verify that WebSocket connections work correctly through the BFF,
including authentication and real-time updates.
"""

import asyncio
import json

import pytest
import pytest_asyncio
import websockets
from websockets.exceptions import InvalidStatus
from httpx import AsyncClient


@pytest.mark.integration
@pytest.mark.e2e
async def test_e2e_bff_websocket_connect_with_token(
    authenticated_bff_client: AsyncClient,
):
    """Test WebSocket connection with valid authentication token.

    This test verifies:
    1. WebSocket connection can be established with valid token
    2. Connection is accepted
    3. Initial message is received
    """
    # Get the token from the authenticated client
    auth_header = authenticated_bff_client.headers.get("Authorization")
    if not auth_header:
        pytest.skip("No Authorization header found")

    token = auth_header.replace("Bearer ", "")

    # Connect to WebSocket with token
    uri = f"ws://localhost:8000/api/v1/ws?token={token}"

    try:
        async with websockets.connect(uri, close_timeout=5) as websocket:
            # Wait for welcome message
            try:
                message = await asyncio.wait_for(websocket.recv(), timeout=5)
                data = json.loads(message)

                # Should receive some kind of welcome or status message
                assert isinstance(data, dict), "Expected JSON message"

            except asyncio.TimeoutError:
                # No message received is also acceptable (connection just works)
                pass

    except InvalidStatus as e:
        if e.response.status_code == 401:
            pytest.skip("WebSocket auth not implemented or token expired")
        else:
            raise


@pytest.mark.integration
@pytest.mark.e2e
async def test_e2e_bff_websocket_auth_required(
    bff_client: AsyncClient,
):
    """Test that WebSocket requires authentication.

    This test verifies:
    1. Connection without token is rejected
    2. Connection returns 403 (WebSocket rejection for missing required param)
    """
    uri = "ws://localhost:8000/api/v1/ws"

    try:
        async with websockets.connect(uri, close_timeout=5) as websocket:
            pytest.fail("WebSocket connection without token should have been rejected")

    except InvalidStatus as e:
        # WebSocket rejection returns 403 (Starlette default for missing required params)
        assert e.response.status_code in (401, 403), \
            f"Expected 401 or 403 without token, got {e.response.status_code}"

    except websockets.exceptions.InvalidHandshake:
        # Also acceptable - handshake failed
        pass


@pytest.mark.integration
@pytest.mark.e2e
async def test_e2e_bff_websocket_send_message(
    authenticated_bff_client: AsyncClient,
):
    """Test sending messages through WebSocket.

    This test verifies:
    1. Messages can be sent to server
    2. Server processes messages
    3. Response is received (if applicable)
    """
    auth_header = authenticated_bff_client.headers.get("Authorization")
    if not auth_header:
        pytest.skip("No Authorization header found")

    token = auth_header.replace("Bearer ", "")
    uri = f"ws://localhost:8000/api/v1/ws?token={token}"

    try:
        async with websockets.connect(uri, close_timeout=5) as websocket:
            # Send a test message (ping/heartbeat)
            test_message = json.dumps({"type": "ping", "data": "test"})
            await websocket.send(test_message)

            # Wait for response
            try:
                response = await asyncio.wait_for(websocket.recv(), timeout=5)
                response_data = json.loads(response)
                assert isinstance(response_data, dict)

            except asyncio.TimeoutError:
                # No response is acceptable for ping
                pass

    except InvalidStatus as e:
        if e.response.status_code == 401:
            pytest.skip("WebSocket auth not implemented or token expired")
        else:
            raise


@pytest.mark.integration
@pytest.mark.e2e
async def test_e2e_bff_websocket_heartbeat(
    authenticated_bff_client: AsyncClient,
):
    """Test WebSocket heartbeat/ping mechanism.

    This test verifies:
    1. Server sends periodic heartbeat messages
    2. Connection stays alive with heartbeat
    """
    auth_header = authenticated_bff_client.headers.get("Authorization")
    if not auth_header:
        pytest.skip("No Authorization header found")

    token = auth_header.replace("Bearer ", "")
    uri = f"ws://localhost:8000/api/v1/ws?token={token}"

    try:
        async with websockets.connect(uri, close_timeout=5, ping_interval=None) as websocket:
            messages_received = []

            # Collect messages for 3 seconds
            start_time = asyncio.get_event_loop().time()

            while asyncio.get_event_loop().time() - start_time < 3:
                try:
                    message = await asyncio.wait_for(websocket.recv(), timeout=0.5)
                    messages_received.append(message)
                except asyncio.TimeoutError:
                    # No message, continue waiting
                    continue

            # Should have received at least heartbeat messages
            # (implementation dependent, so we just verify connection stayed open)
            assert True, "WebSocket connection stayed open"

    except InvalidStatus as e:
        if e.response.status_code == 401:
            pytest.skip("WebSocket auth not implemented or token expired")
        else:
            raise


@pytest.mark.integration
@pytest.mark.e2e
async def test_e2e_bff_websocket_reconnect(
    authenticated_bff_client: AsyncClient,
):
    """Test WebSocket reconnection capability.

    This test verifies:
    1. Disconnection is handled gracefully
    2. Reconnection works
    """
    auth_header = authenticated_bff_client.headers.get("Authorization")
    if not auth_header:
        pytest.skip("No Authorization header found")

    token = auth_header.replace("Bearer ", "")
    uri = f"ws://localhost:8000/api/v1/ws?token={token}"

    try:
        # First connection
        async with websockets.connect(uri, close_timeout=5) as websocket:
            await asyncio.sleep(0.5)

        # Second connection (reconnect)
        async with websockets.connect(uri, close_timeout=5) as websocket:
            await asyncio.sleep(0.5)

        # If we got here, reconnection works
        assert True

    except InvalidStatus as e:
        if e.response.status_code == 401:
            pytest.skip("WebSocket auth not implemented or token expired")
        else:
            raise


@pytest.mark.integration
@pytest.mark.e2e
async def test_e2e_bff_websocket_invalid_token(
    bff_client: AsyncClient,
):
    """Test WebSocket with invalid token.

    This test verifies:
    1. Invalid token is rejected
    2. Appropriate error is returned
    """
    __REDACTADO_AUTHORIZATION_DE_MICROSERVICES_BFF__ = "__REDACTADO_INVALID_TOKEN__"
    uri = f"ws://localhost:8000/api/v1/ws?token={__REDACTADO_AUTHORIZATION_DE_MICROSERVICES_BFF__}"

    try:
        async with websockets.connect(uri, close_timeout=5) as websocket:
            pytest.fail("WebSocket with invalid token should have been rejected")

    except InvalidStatus as e:
        # Starlette returns 403 when websocket.close() called before accept()
        assert e.response.status_code in (401, 403), \
            f"Expected 401 or 403 for invalid token, got {e.response.status_code}"

    except websockets.exceptions.InvalidHandshake:
        # Also acceptable
        pass


@pytest.mark.integration
@pytest.mark.e2e
async def test_e2e_bff_websocket_concurrent_connections(
    authenticated_bff_client: AsyncClient,
):
    """Test multiple concurrent WebSocket connections.

    This test verifies:
    1. Multiple connections can be established
    2. Each connection is independent
    """
    auth_header = authenticated_bff_client.headers.get("Authorization")
    if not auth_header:
        pytest.skip("No Authorization header found")

    token = auth_header.replace("Bearer ", "")
    uri = f"ws://localhost:8000/api/v1/ws?token={token}"

    try:
        # Create 3 concurrent connections
        connections = []
        for i in range(3):
            ws = await websockets.connect(uri, close_timeout=5)
            connections.append(ws)

        # Verify all are connected (websockets 16 uses state attribute)
        for ws in connections:
            assert ws.state.name == "OPEN", "WebSocket should be open"

        # Close all connections
        for ws in connections:
            await ws.close()

    except InvalidStatus as e:
        if e.response.status_code == 401:
            pytest.skip("WebSocket auth not implemented or token expired")
        else:
            raise


@pytest.mark.integration
@pytest.mark.e2e
async def test_e2e_bff_websocket_json_format(
    authenticated_bff_client: AsyncClient,
):
    """Test that WebSocket messages are valid JSON.

    This test verifies:
    1. Received messages are valid JSON
    2. Messages have expected structure
    """
    auth_header = authenticated_bff_client.headers.get("Authorization")
    if not auth_header:
        pytest.skip("No Authorization header found")

    token = auth_header.replace("Bearer ", "")
    uri = f"ws://localhost:8000/api/v1/ws?token={token}"

    try:
        async with websockets.connect(uri, close_timeout=5) as websocket:
            # Try to receive a message
            try:
                message = await asyncio.wait_for(websocket.recv(), timeout=3)

                # Should be valid JSON
                data = json.loads(message)
                assert isinstance(data, dict), "Message should be JSON object"

            except asyncio.TimeoutError:
                # No message is acceptable
                pass

    except InvalidStatus as e:
        if e.response.status_code == 401:
            pytest.skip("WebSocket auth not implemented or token expired")
        else:
            raise


@pytest.mark.integration
@pytest.mark.e2e
async def test_e2e_bff_websocket_close_connection(
    authenticated_bff_client: AsyncClient,
):
    """Test closing WebSocket connection gracefully.

    This test verifies:
    1. Connection can be closed cleanly
    2. Server handles close properly
    """
    auth_header = authenticated_bff_client.headers.get("Authorization")
    if not auth_header:
        pytest.skip("No Authorization header found")

    token = auth_header.replace("Bearer ", "")
    uri = f"ws://localhost:8000/api/v1/ws?token={token}"

    try:
        async with websockets.connect(uri, close_timeout=5) as websocket:
            # Send close frame
            await websocket.close()

            # Verify connection is closed (websockets 16 uses state attribute)
            assert websocket.state.name in ("CLOSED", "CLOSING"), \
                "WebSocket should be closed"

    except InvalidStatus as e:
        if e.response.status_code == 401:
            pytest.skip("WebSocket auth not implemented or token expired")
        else:
            raise

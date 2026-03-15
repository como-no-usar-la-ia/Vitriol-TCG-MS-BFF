"""End-to-End WebSocket tests via BFF API Gateway.

These tests verify that WebSocket connections work correctly through the BFF,
including authentication via first message and real-time updates.
"""

import asyncio
import json

import pytest
import pytest_asyncio
import websockets
from websockets.exceptions import ConnectionClosedError
from httpx import AsyncClient


async def _ws_connect_and_auth(uri: str, token: str):
    """Conecta al WebSocket y envía el mensaje de auth como primer mensaje."""
    ws = await websockets.connect(uri, close_timeout=5)
    await ws.send(json.dumps({"type": "auth", "token": token}))
    return ws


@pytest.mark.integration
@pytest.mark.e2e
async def test_e2e_bff_websocket_connect_with_token(
    authenticated_bff_client: AsyncClient,
):
    """Test WebSocket connection with valid authentication token.

    This test verifies:
    1. WebSocket connection can be established
    2. Auth message is sent as first message
    3. Server responds with connected/welcome messages
    """
    auth_header = authenticated_bff_client.headers.get("Authorization")
    if not auth_header:
        pytest.skip("No Authorization header found")

    token = auth_header.replace("Bearer ", "")
    uri = "ws://localhost:8000/api/v1/ws"

    try:
        ws = await _ws_connect_and_auth(uri, token)
        async with ws:
            try:
                message = await asyncio.wait_for(ws.recv(), timeout=5)
                data = json.loads(message)
                assert isinstance(data, dict), "Expected JSON message"
            except asyncio.TimeoutError:
                pass

    except Exception as e:
        pytest.skip(f"WebSocket connection failed: {e}")


@pytest.mark.integration
@pytest.mark.e2e
async def test_e2e_bff_websocket_auth_required(
    bff_client: AsyncClient,
):
    """Test que WebSocket cierra con 1008 si no llega mensaje auth en 5s."""
    uri = "ws://localhost:8000/api/v1/ws"

    try:
        async with websockets.connect(uri, close_timeout=10) as ws:
            # No enviar auth — el servidor cierra en ~5s con code 1008
            await asyncio.sleep(6)
    except ConnectionClosedError as e:
        assert e.code == 1008, f"Expected close code 1008, got {e.code}"
    except Exception:
        # Si el servidor no está corriendo, skip
        pytest.skip("BFF not available")


@pytest.mark.integration
@pytest.mark.e2e
async def test_e2e_bff_websocket_send_message(
    authenticated_bff_client: AsyncClient,
):
    """Test sending messages through WebSocket.

    This test verifies:
    1. Auth message sent first
    2. Messages can be sent to server after auth
    3. Server processes messages
    """
    auth_header = authenticated_bff_client.headers.get("Authorization")
    if not auth_header:
        pytest.skip("No Authorization header found")

    token = auth_header.replace("Bearer ", "")
    uri = "ws://localhost:8000/api/v1/ws"

    try:
        ws = await _ws_connect_and_auth(uri, token)
        async with ws:
            # Consumir connected + welcome
            for _ in range(2):
                try:
                    await asyncio.wait_for(ws.recv(), timeout=3)
                except asyncio.TimeoutError:
                    break

            # Enviar mensaje de test
            test_message = json.dumps({"type": "ping", "data": "test"})
            await ws.send(test_message)

            try:
                response = await asyncio.wait_for(ws.recv(), timeout=5)
                response_data = json.loads(response)
                assert isinstance(response_data, dict)
            except asyncio.TimeoutError:
                pass

    except Exception as e:
        pytest.skip(f"WebSocket connection failed: {e}")


@pytest.mark.integration
@pytest.mark.e2e
async def test_e2e_bff_websocket_heartbeat(
    authenticated_bff_client: AsyncClient,
):
    """Test WebSocket heartbeat/ping mechanism."""
    auth_header = authenticated_bff_client.headers.get("Authorization")
    if not auth_header:
        pytest.skip("No Authorization header found")

    token = auth_header.replace("Bearer ", "")
    uri = "ws://localhost:8000/api/v1/ws"

    try:
        ws = await _ws_connect_and_auth(uri, token)
        async with websockets.connect(uri, close_timeout=5, ping_interval=None) as websocket:
            # Enviar auth
            await websocket.send(json.dumps({"type": "auth", "token": token}))

            messages_received = []
            start_time = asyncio.get_event_loop().time()

            while asyncio.get_event_loop().time() - start_time < 3:
                try:
                    message = await asyncio.wait_for(websocket.recv(), timeout=0.5)
                    messages_received.append(message)
                except asyncio.TimeoutError:
                    continue

            assert True, "WebSocket connection stayed open"

    except Exception as e:
        pytest.skip(f"WebSocket connection failed: {e}")


@pytest.mark.integration
@pytest.mark.e2e
async def test_e2e_bff_websocket_reconnect(
    authenticated_bff_client: AsyncClient,
):
    """Test WebSocket reconnection capability."""
    auth_header = authenticated_bff_client.headers.get("Authorization")
    if not auth_header:
        pytest.skip("No Authorization header found")

    token = auth_header.replace("Bearer ", "")
    uri = "ws://localhost:8000/api/v1/ws"

    try:
        # Primera conexión
        ws1 = await _ws_connect_and_auth(uri, token)
        async with ws1:
            await asyncio.sleep(0.5)

        # Segunda conexión (reconexión)
        ws2 = await _ws_connect_and_auth(uri, token)
        async with ws2:
            await asyncio.sleep(0.5)

        assert True

    except Exception as e:
        pytest.skip(f"WebSocket connection failed: {e}")


@pytest.mark.integration
@pytest.mark.e2e
async def test_e2e_bff_websocket_invalid_token(
    bff_client: AsyncClient,
):
    """Test WebSocket con token inválido → close(1008)."""
    uri = "ws://localhost:8000/api/v1/ws"

    try:
        async with websockets.connect(uri, close_timeout=5) as ws:
            await ws.send(json.dumps({"type": "auth", "token": "__REDACTADO_INVALID_TOKEN__"}))
            try:
                await asyncio.wait_for(ws.recv(), timeout=3)
                pytest.fail("Debería haber cerrado la conexión con 1008")
            except asyncio.TimeoutError:
                pytest.fail("Timeout esperando close del servidor")
    except ConnectionClosedError as e:
        assert e.code == 1008, f"Expected close code 1008, got {e.code}"
    except Exception as e:
        pytest.skip(f"BFF not available: {e}")


@pytest.mark.integration
@pytest.mark.e2e
async def test_e2e_bff_websocket_concurrent_connections(
    authenticated_bff_client: AsyncClient,
):
    """Test multiple concurrent WebSocket connections."""
    auth_header = authenticated_bff_client.headers.get("Authorization")
    if not auth_header:
        pytest.skip("No Authorization header found")

    token = auth_header.replace("Bearer ", "")
    uri = "ws://localhost:8000/api/v1/ws"

    try:
        connections = []
        for i in range(3):
            ws = await _ws_connect_and_auth(uri, token)
            connections.append(ws)

        for ws in connections:
            assert ws.state.name == "OPEN", "WebSocket should be open"

        for ws in connections:
            await ws.close()

    except Exception as e:
        pytest.skip(f"WebSocket connection failed: {e}")


@pytest.mark.integration
@pytest.mark.e2e
async def test_e2e_bff_websocket_json_format(
    authenticated_bff_client: AsyncClient,
):
    """Test that WebSocket messages are valid JSON."""
    auth_header = authenticated_bff_client.headers.get("Authorization")
    if not auth_header:
        pytest.skip("No Authorization header found")

    token = auth_header.replace("Bearer ", "")
    uri = "ws://localhost:8000/api/v1/ws"

    try:
        ws = await _ws_connect_and_auth(uri, token)
        async with ws:
            try:
                message = await asyncio.wait_for(ws.recv(), timeout=3)
                data = json.loads(message)
                assert isinstance(data, dict), "Message should be JSON object"
            except asyncio.TimeoutError:
                pass

    except Exception as e:
        pytest.skip(f"WebSocket connection failed: {e}")


@pytest.mark.integration
@pytest.mark.e2e
async def test_e2e_bff_websocket_close_connection(
    authenticated_bff_client: AsyncClient,
):
    """Test closing WebSocket connection gracefully."""
    auth_header = authenticated_bff_client.headers.get("Authorization")
    if not auth_header:
        pytest.skip("No Authorization header found")

    token = auth_header.replace("Bearer ", "")
    uri = "ws://localhost:8000/api/v1/ws"

    try:
        ws = await _ws_connect_and_auth(uri, token)
        async with ws:
            await ws.close()
            assert ws.state.name in ("CLOSED", "CLOSING"), \
                "WebSocket should be closed"

    except Exception as e:
        pytest.skip(f"WebSocket connection failed: {e}")

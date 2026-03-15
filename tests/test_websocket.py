"""Tests for WebSocket connection manager and routes."""

from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import UUID, uuid4

import pytest
from fastapi import WebSocket, WebSocketDisconnect
from fastapi.testclient import TestClient

from bff_service.api.dependencies import CurrentUser
from bff_service.api.websocket.manager import (
    WSClient,
    ConnectionManager,
    get_connection_manager,
    reset_connection_manager,
)


# ================================================================================
# Fixtures
# ================================================================================


@pytest.fixture
def reset_manager():
    """Reset connection manager before each test."""
    reset_connection_manager()
    yield
    reset_connection_manager()


@pytest.fixture
def mock_user() -> CurrentUser:
    """Create a mock user."""
    return CurrentUser(
        user_id=UUID("00000000-0000-0000-0000-000000000001"),
        tenant_id=UUID("00000000-0000-0000-0000-000000000001"),
        email="test@example.com",
        role="user",
    )


@pytest.fixture
def mock_websocket() -> WebSocket:
    """Create a mock WebSocket."""
    ws = MagicMock(spec=WebSocket)
    ws.accept = AsyncMock()
    ws.send_text = AsyncMock()
    ws.receive_text = AsyncMock()
    ws.close = AsyncMock()
    return ws


@pytest.fixture
def manager(reset_manager) -> ConnectionManager:
    """Get a fresh connection manager."""
    return get_connection_manager()


# ================================================================================
# WSClient Tests
# ================================================================================


class TestWSClient:
    """Tests for WSClient dataclass."""

    def test_ws_client_creation(self) -> None:
        """Test creating a WSClient instance."""
        client = WSClient(
            id="client123",
            websocket=MagicMock(),
            user_id="user123",
            tenant_id="tenant123",
            connected_at=datetime.now(UTC),
        )

        assert client.id == "client123"
        assert client.user_id == "user123"
        assert client.tenant_id == "tenant123"
        assert len(client.subscriptions) == 0

    @pytest.mark.asyncio
    async def test_ws_client_send_success(self) -> None:
        """Test sending data to client successfully."""
        ws = MagicMock()
        ws.send_text = AsyncMock()

        client = WSClient(
            id="client123",
            websocket=ws,
            user_id="user123",
            tenant_id="tenant123",
            connected_at=datetime.now(UTC),
        )

        await client.send({"type": "test", "data": "value"})

        ws.send_text.assert_called_once()
        import json
        assert json.loads(ws.send_text.call_args[0][0]) == {"type": "test", "data": "value"}

    @pytest.mark.asyncio
    async def test_ws_client_send_failure(self) -> None:
        """Test sending data to client when WebSocket fails."""
        ws = MagicMock()
        ws.send_text = AsyncMock(side_effect=Exception("Connection closed"))

        client = WSClient(
            id="client123",
            websocket=ws,
            user_id="user123",
            tenant_id="tenant123",
            connected_at=datetime.now(UTC),
        )

        # send() now returns False on failure instead of raising
        result = await client.send({"type": "test"})
        assert result is False


# ================================================================================
# ConnectionManager Init Tests
# ================================================================================


class TestConnectionManagerInit:
    """Tests for ConnectionManager initialization."""

    def test_init_empty_manager(self) -> None:
        """Test manager starts with empty state."""
        reset_connection_manager()
        manager = get_connection_manager()

        assert manager.active_connections == 0
        assert len(manager._connections) == 0
        assert len(manager._user_connections) == 0
        assert len(manager._topic_subscriptions) == 0


# ================================================================================
# ConnectionManager Connect Tests
# ================================================================================


class TestConnectionManagerConnect:
    """Tests for ConnectionManager.connect method."""

    @pytest.mark.asyncio
    async def test_connect_registers_client(self, manager: ConnectionManager, mock_websocket: WebSocket, mock_user: CurrentUser) -> None:
        """Test that connect registers a new client."""
        client = await manager.connect(mock_websocket, mock_user)

        assert manager.active_connections == 1
        assert client.id in manager._connections
        assert str(mock_user.user_id) in manager._user_connections
        assert client.id in manager._user_connections[str(mock_user.user_id)]

    @pytest.mark.asyncio
    async def test_connect_sends_welcome(self, manager: ConnectionManager, mock_websocket: WebSocket, mock_user: CurrentUser) -> None:
        """Test that connect sends a welcome message."""
        client = await manager.connect(mock_websocket, mock_user)

        mock_websocket.send_text.assert_called()
        import json
        message = json.loads(mock_websocket.send_text.call_args[0][0])
        assert message["type"] == "connected"
        assert message["client_id"] == client.id

    @pytest.mark.asyncio
    async def test_connect_multiple_clients_same_user(self, manager: ConnectionManager, mock_websocket: WebSocket, mock_user: CurrentUser) -> None:
        """Test that multiple connections from same user are tracked."""
        ws1 = MagicMock(spec=WebSocket)
        ws1.accept = AsyncMock()
        ws1.send_text = AsyncMock()

        ws2 = MagicMock(spec=WebSocket)
        ws2.accept = AsyncMock()
        ws2.send_text = AsyncMock()

        await manager.connect(ws1, mock_user)
        await manager.connect(ws2, mock_user)

        assert manager.active_connections == 2
        user_conns = manager.get_user_connections(mock_user.user_id)
        assert len(user_conns) == 2


# ================================================================================
# ConnectionManager Disconnect Tests
# ================================================================================


class TestConnectionManagerDisconnect:
    """Tests for ConnectionManager.disconnect method."""

    @pytest.mark.asyncio
    async def test_disconnect_removes_client(self, manager: ConnectionManager, mock_websocket: WebSocket, mock_user: CurrentUser) -> None:
        """Test that disconnect removes a client."""
        client = await manager.connect(mock_websocket, mock_user)
        client_id = client.id

        await manager.disconnect(client_id)

        assert manager.active_connections == 0
        assert client_id not in manager._connections

    @pytest.mark.asyncio
    async def test_disconnect_removes_from_user_connections(self, manager: ConnectionManager, mock_websocket: WebSocket, mock_user: CurrentUser) -> None:
        """Test that disconnect removes from user connections."""
        client = await manager.connect(mock_websocket, mock_user)
        client_id = client.id
        user_id = str(mock_user.user_id)

        await manager.disconnect(client_id)

        assert user_id not in manager._user_connections

    @pytest.mark.asyncio
    async def test_disconnect_unknown_client(self, manager: ConnectionManager) -> None:
        """Test that disconnecting unknown client doesn't raise."""
        # Should not raise
        await manager.disconnect("unknown_client_id")

    @pytest.mark.asyncio
    async def test_disconnect_with_subscriptions(self, manager: ConnectionManager, mock_websocket: WebSocket, mock_user: CurrentUser) -> None:
        """Test that disconnect removes client from subscriptions."""
        client = await manager.connect(mock_websocket, mock_user)
        manager.subscribe(client.id, "test_topic")

        await manager.disconnect(client.id)

        # After disconnect, the client should be removed from topic subscriptions
        # (topic may still exist but client should not be in it)
        if "test_topic" in manager._topic_subscriptions:
            assert client.id not in manager._topic_subscriptions["test_topic"]


# ================================================================================
# ConnectionManager Subscribe/Unsubscribe Tests
# ================================================================================


class TestConnectionManagerSubscribe:
    """Tests for ConnectionManager.subscribe method."""

    def test_subscribe_registers_topic(self, manager: ConnectionManager, mock_websocket: WebSocket, mock_user: CurrentUser) -> None:
        """Test subscribing to a topic."""
        # Note: connect is async but we're using it in sync test
        import asyncio
        client = asyncio.run(manager.connect(mock_websocket, mock_user))

        manager.subscribe(client.id, "test_topic")

        assert "test_topic" in manager._topic_subscriptions
        assert client.id in manager._topic_subscriptions["test_topic"]
        assert "test_topic" in client.subscriptions

    def test_subscribe_unknown_client(self, manager: ConnectionManager) -> None:
        """Test subscribing unknown client doesn't raise."""
        # Should not raise
        manager.subscribe("unknown_client", "test_topic")
        assert "test_topic" not in manager._topic_subscriptions


class TestConnectionManagerUnsubscribe:
    """Tests for ConnectionManager.unsubscribe method."""

    def test_unsubscribe_removes_topic(self, manager: ConnectionManager, mock_websocket: WebSocket, mock_user: CurrentUser) -> None:
        """Test unsubscribing from a topic."""
        import asyncio
        client = asyncio.run(manager.connect(mock_websocket, mock_user))
        manager.subscribe(client.id, "test_topic")

        manager.unsubscribe(client.id, "test_topic")

        assert "test_topic" not in manager._topic_subscriptions
        assert "test_topic" not in client.subscriptions

    def test_unsubscribe_removes_topic_when_empty(self, manager: ConnectionManager) -> None:
        """Test that topic is removed when last subscriber leaves."""
        # Create a mock client and register it
        ws = MagicMock(spec=WebSocket)
        ws.accept = AsyncMock()
        ws.send_text = AsyncMock()

        import asyncio
        from uuid import UUID
        user = CurrentUser(
            user_id=UUID("00000000-0000-0000-0000-000000000001"),
            tenant_id=UUID("00000000-0000-0000-0000-000000000001"),
            email="test@example.com",
            role="user",
        )
        client = asyncio.run(manager.connect(ws, user))
        manager.subscribe(client.id, "test_topic")

        manager.unsubscribe(client.id, "test_topic")

        # Topic should be removed when last subscriber leaves
        assert "test_topic" not in manager._topic_subscriptions

    def test_unsubscribe_unknown_client(self, manager: ConnectionManager) -> None:
        """Test unsubscribing unknown client doesn't raise."""
        # Should not raise
        manager.unsubscribe("unknown_client", "test_topic")


# ================================================================================
# ConnectionManager Send Tests
# ================================================================================


class TestConnectionManagerSend:
    """Tests for ConnectionManager send methods."""

    @pytest.mark.asyncio
    async def test_send_to_client_success(self, manager: ConnectionManager, mock_websocket: WebSocket, mock_user: CurrentUser) -> None:
        """Test sending to a specific client."""
        client = await manager.connect(mock_websocket, mock_user)

        result = await manager.send_to_client(client.id, {"type": "test"})

        assert result is True
        mock_websocket.send_text.assert_called()

    @pytest.mark.asyncio
    async def test_send_to_client_not_found(self, manager: ConnectionManager) -> None:
        """Test sending to non-existent client."""
        result = await manager.send_to_client("unknown_client", {"type": "test"})

        assert result is False

    @pytest.mark.asyncio
    async def test_send_to_client_failure_disconnects(self, manager: ConnectionManager, mock_websocket: WebSocket, mock_user: CurrentUser) -> None:
        """Test that send failure disconnects the client."""
        client = await manager.connect(mock_websocket, mock_user)
        # Make send fail after connect
        mock_websocket.send_text = AsyncMock(side_effect=Exception("Send failed"))

        result = await manager.send_to_client(client.id, {"type": "test"})

        assert result is False
        assert manager.active_connections == 0

    @pytest.mark.asyncio
    async def test_broadcast_to_user(self, manager: ConnectionManager, mock_websocket: WebSocket, mock_user: CurrentUser) -> None:
        """Test broadcasting to user's connections."""
        client = await manager.connect(mock_websocket, mock_user)

        count = await manager.broadcast_to_user(mock_user.user_id, {"type": "test"})

        assert count == 1
        mock_websocket.send_text.assert_called()

    @pytest.mark.asyncio
    async def test_broadcast_to_user_exclude_client(self, manager: ConnectionManager, mock_user: CurrentUser) -> None:
        """Test broadcasting with client exclusion."""
        ws1 = MagicMock(spec=WebSocket)
        ws1.accept = AsyncMock()
        ws1.send_text = AsyncMock()

        ws2 = MagicMock(spec=WebSocket)
        ws2.accept = AsyncMock()
        ws2.send_text = AsyncMock()

        client1 = await manager.connect(ws1, mock_user)
        client2 = await manager.connect(ws2, mock_user)

        # Reset mocks after connect to ignore the welcome messages
        ws1.send_text.reset_mock()
        ws2.send_text.reset_mock()

        count = await manager.broadcast_to_user(
            mock_user.user_id,
            {"type": "test"},
            exclude_client=client1.id
        )

        assert count == 1
        ws2.send_text.assert_called_once()
        ws1.send_text.assert_not_called()

    @pytest.mark.asyncio
    async def test_broadcast_to_topic(self, manager: ConnectionManager, mock_websocket: WebSocket, mock_user: CurrentUser) -> None:
        """Test broadcasting to topic subscribers."""
        client = await manager.connect(mock_websocket, mock_user)
        manager.subscribe(client.id, "test_topic")

        count = await manager.broadcast_to_topic("test_topic", {"type": "test"})

        assert count == 1
        mock_websocket.send_text.assert_called()

    @pytest.mark.asyncio
    async def test_broadcast_to_all(self, manager: ConnectionManager, mock_websocket: WebSocket, mock_user: CurrentUser) -> None:
        """Test broadcasting to all connected clients."""
        await manager.connect(mock_websocket, mock_user)

        count = await manager.broadcast_to_all({"type": "test"})

        assert count == 1
        mock_websocket.send_text.assert_called()


# ================================================================================
# ConnectionManager Query Tests
# ================================================================================


class TestConnectionManagerQueries:
    """Tests for ConnectionManager query methods."""

    def test_get_user_connections(self, manager: ConnectionManager, mock_websocket: WebSocket, mock_user: CurrentUser) -> None:
        """Test getting user's connection IDs."""
        import asyncio
        asyncio.run(manager.connect(mock_websocket, mock_user))

        connections = manager.get_user_connections(mock_user.user_id)

        assert len(connections) == 1

    def test_get_user_connections_none(self, manager: ConnectionManager) -> None:
        """Test getting connections for user with no connections."""
        connections = manager.get_user_connections("unknown_user")

        assert connections == []

    def test_get_connection_info(self, manager: ConnectionManager, mock_websocket: WebSocket, mock_user: CurrentUser) -> None:
        """Test getting connection information."""
        import asyncio
        client = asyncio.run(manager.connect(mock_websocket, mock_user))

        info = manager.get_connection_info(client.id)

        assert info is not None
        assert info["client_id"] == client.id
        assert info["user_id"] == client.user_id
        assert info["tenant_id"] == client.tenant_id

    def test_get_connection_info_not_found(self, manager: ConnectionManager) -> None:
        """Test getting info for non-existent connection."""
        info = manager.get_connection_info("unknown_client")

        assert info is None

    def test_get_stats(self, manager: ConnectionManager, mock_websocket: WebSocket, mock_user: CurrentUser) -> None:
        """Test getting connection manager statistics."""
        import asyncio
        client = asyncio.run(manager.connect(mock_websocket, mock_user))
        manager.subscribe(client.id, "test_topic")

        stats = manager.get_stats()

        assert stats["total_connections"] == 1
        assert stats["total_users"] == 1
        assert stats["total_topics"] == 1
        assert stats["connections_per_user"][str(mock_user.user_id)] == 1
        assert stats["subscribers_per_topic"]["test_topic"] == 1


# ================================================================================
# Singleton Tests
# ================================================================================


class TestConnectionManagerSingleton:
    """Tests for connection manager singleton."""

    def test_get_connection_manager_singleton(self, reset_manager) -> None:
        """Test that get_connection_manager returns same instance."""
        manager1 = get_connection_manager()
        manager2 = get_connection_manager()

        assert manager1 is manager2

    def test_reset_connection_manager(self, reset_manager) -> None:
        """Test that reset creates new instance."""
        manager1 = get_connection_manager()
        reset_connection_manager()
        manager2 = get_connection_manager()

        assert manager1 is not manager2


# ================================================================================
# WebSocket Routes Tests
# ================================================================================


class TestWebSocketRoutes:
    """Tests for WebSocket HTTP endpoints - __REDACTADO_PASSWORDS__ validation."""

    def test_routes_module_exists(self) -> None:
        """Test that routes module can be imported."""
        from bff_service.api.websocket import routes
        assert routes is not None
        assert hasattr(routes, "router")

    def test_ws_message_schema(self) -> None:
        """Test WSMessage schema validation."""
        from bff_service.api.websocket.routes import WSMessage

        # Valid message
        msg = WSMessage(type="subscribe", data={"topic": "test"})
        assert msg.type == "subscribe"
        assert msg.data == {"topic": "test"}

        # Message without data
        msg2 = WSMessage(type="ping")
        assert msg2.type == "ping"
        assert msg2.data is None

    def test_ws_subscribe_schema(self) -> None:
        """Test WSSubscribe schema validation."""
        from bff_service.api.websocket.routes import WSSubscribe

        sub = WSSubscribe(topic="test_topic")
        assert sub.topic == "test_topic"

    def test_ws_broadcast_schema(self) -> None:
        """Test WSBroadcast schema validation."""
        from bff_service.api.websocket.routes import WSBroadcast

        broadcast = WSBroadcast(type="event", data={"message": "hello"})
        assert broadcast.type == "event"
        assert broadcast.data == {"message": "hello"}


# ================================================================================
# Handle Message Tests
# ================================================================================


class TestHandleMessage:
    """Tests for handle_message function."""

    @pytest.fixture
    def client(self, manager: ConnectionManager, mock_websocket: WebSocket, mock_user: CurrentUser):
        """Create a connected client."""
        import asyncio
        return asyncio.run(manager.connect(mock_websocket, mock_user))

    @pytest.mark.asyncio
    async def test_handle_subscribe_message(self, manager: ConnectionManager, client: WSClient) -> None:
        """Test handling subscribe message."""
        from bff_service.api.websocket.routes import handle_message

        message = {"type": "subscribe", "data": {"topic": "test_topic"}}

        await handle_message(client, message, manager)

        assert "test_topic" in client.subscriptions
        mock_websocket = client.websocket
        # Check that confirmation was sent
        assert mock_websocket.send_text.called

    @pytest.mark.asyncio
    async def test_handle_unsubscribe_message(self, manager: ConnectionManager, client: WSClient) -> None:
        """Test handling unsubscribe message."""
        from bff_service.api.websocket.routes import handle_message

        # First subscribe
        manager.subscribe(client.id, "test_topic")

        message = {"type": "unsubscribe", "data": {"topic": "test_topic"}}

        await handle_message(client, message, manager)

        assert "test_topic" not in client.subscriptions

    @pytest.mark.asyncio
    async def test_handle_broadcast_message(self, manager: ConnectionManager, mock_user: CurrentUser) -> None:
        """Test handling broadcast message."""
        from bff_service.api.websocket.routes import handle_message

        # Create two WebSocket mocks
        ws1 = MagicMock(spec=WebSocket)
        ws1.accept = AsyncMock()
        ws1.send_text = AsyncMock()

        ws2 = MagicMock(spec=WebSocket)
        ws2.accept = AsyncMock()
        ws2.send_text = AsyncMock()

        # Connect both clients
        client1 = await manager.connect(ws1, mock_user)
        client2 = await manager.connect(ws2, mock_user)

        # Reset mocks to ignore welcome messages
        ws1.send_text.reset_mock()
        ws2.send_text.reset_mock()

        message = {
            "type": "broadcast",
            "data": {"message": "hello from client1"}
        }

        await handle_message(client1, message, manager)

        # Second client should have received the message
        ws2.send_text.assert_called()
        import json
        sent_data = json.loads(ws2.send_text.call_args[0][0])
        assert sent_data["type"] == "user_message"

    @pytest.mark.asyncio
    async def test_handle_unknown_message_type(self, manager: ConnectionManager, client: WSClient) -> None:
        """Test handling unknown message type."""
        from bff_service.api.websocket.routes import handle_message

        message = {"type": "unknown_type", "data": {}}

        await handle_message(client, message, manager)

        # Should receive error message
        mock_websocket = client.websocket
        assert mock_websocket.send_text.called


# ================================================================================
# WebSocket HTTP Routes Tests
# ================================================================================


class TestWebSocketHTTPRoutes:
    """Tests for WebSocket HTTP endpoints (/ws/stats, /ws/broadcast)."""

    @pytest.fixture
    def app_with_ws_routes(self):
        """Create test app with WebSocket routes."""
        from fastapi import FastAPI, Depends
        from bff_service.api.dependencies import get_current_user
        from bff_service.api.websocket.routes import router as ws_router

        app = FastAPI()

        # Mock auth middleware
        app.dependency_overrides[get_current_user] = lambda: CurrentUser(
            user_id="test-user-id",
            tenant_id="test-tenant-id",
            email="test@example.com",
            role="user",
        )

        app.include_router(ws_router, prefix="/api/v1")
        return app

    @pytest.mark.asyncio
    async def test_get_websocket_stats_for_user(self, app_with_ws_routes, reset_manager) -> None:
        """Test /ws/stats endpoint for regular user."""
        from starlette.testclient import TestClient

        client = TestClient(app_with_ws_routes)
        response = client.get(
            "/api/v1/ws/stats",
            headers={"Authorization": "Bearer __REDACTADO_AUTHORIZATION_DE_MICROSERVICES_BFF__"}
        )

        # Regular users see only their connections
        assert response.status_code == 200
        data = response.json()
        assert "my_connections" in data
        assert "my_connection_ids" in data

    @pytest.mark.asyncio
    async def test_get_websocket_stats_for_admin(self, app_with_ws_routes, reset_manager) -> None:
        """Test /ws/stats endpoint for admin user."""
        from starlette.testclient import TestClient

        # Create new app with admin override
        from fastapi import FastAPI
        from bff_service.api.dependencies import get_current_user
        from bff_service.api.websocket.routes import router as ws_router

        app = FastAPI()
        app.dependency_overrides[get_current_user] = lambda: CurrentUser(
            user_id="admin-user-id",
            tenant_id="test-tenant-id",
            email="admin@example.com",
            role="admin",
        )
        app.include_router(ws_router, prefix="/api/v1")

        test_client = TestClient(app)
        response = test_client.get(
            "/api/v1/ws/stats",
            headers={"Authorization": "Bearer __REDACTADO_AUTHORIZATION_DE_MICROSERVICES_BFF__"}
        )

        # Admins see all stats
        assert response.status_code == 200
        data = response.json()
        assert "total_connections" in data
        assert "total_users" in data
        assert "total_topics" in data

    @pytest.mark.asyncio
    async def test_broadcast_to_user_api(self, app_with_ws_routes, reset_manager, mock_user: CurrentUser) -> None:
        """Test /ws/broadcast HTTP endpoint."""
        from starlette.testclient import TestClient

        # Connect a WebSocket client first
        manager = get_connection_manager()
        ws = MagicMock(spec=WebSocket)
        ws.accept = AsyncMock()
        ws.send_text = AsyncMock()
        await manager.connect(ws, mock_user)

        # Reset mock to ignore welcome message
        ws.send_text.reset_mock()

        client = TestClient(app_with_ws_routes)
        response = client.post(
            "/api/v1/ws/broadcast",
            json={"type": "test_event", "data": {"message": "hello"}},
            headers={"Authorization": "Bearer __REDACTADO_AUTHORIZATION_DE_MICROSERVICES_BFF__"}
        )

        assert response.status_code == 200
        data = response.json()
        assert data["sent"] is True
        assert "recipients" in data

    @pytest.mark.asyncio
    async def test_broadcast_to_user_api_no_connections(self, app_with_ws_routes, reset_manager) -> None:
        """Test /ws/broadcast with no active connections."""
        from starlette.testclient import TestClient

        # No connections
        client = TestClient(app_with_ws_routes)
        response = client.post(
            "/api/v1/ws/broadcast",
            json={"type": "test_event", "data": {"message": "hello"}},
            headers={"Authorization": "Bearer __REDACTADO_AUTHORIZATION_DE_MICROSERVICES_BFF__"}
        )

        assert response.status_code == 200
        data = response.json()
        assert data["recipients"] == 0


# ================================================================================
# Handle Message Edge Cases
# ================================================================================


class TestHandleMessageEdgeCases:
    """Tests for handle_message edge cases."""

    @pytest.fixture
    def client(self, manager: ConnectionManager, mock_websocket: WebSocket, mock_user: CurrentUser):
        """Create a connected client."""
        import asyncio
        return asyncio.run(manager.connect(mock_websocket, mock_user))

    @pytest.mark.asyncio
    async def test_handle_subscribe_message_no_topic(self, manager: ConnectionManager, client: WSClient) -> None:
        """Test handling subscribe message without topic."""
        from bff_service.api.websocket.routes import handle_message

        message = {"type": "subscribe", "data": {}}

        # Should not crash, just ignore
        await handle_message(client, message, manager)

        # No subscription should be registered
        assert len(client.subscriptions) == 0

    @pytest.mark.asyncio
    async def test_handle_unsubscribe_message_no_topic(self, manager: ConnectionManager, client: WSClient) -> None:
        """Test handling unsubscribe message without topic."""
        from bff_service.api.websocket.routes import handle_message

        # First subscribe
        manager.subscribe(client.id, "test_topic")

        message = {"type": "unsubscribe", "data": {}}

        # Should not crash, just ignore
        await handle_message(client, message, manager)

        # Subscription should still exist since no topic was specified
        assert "test_topic" in client.subscriptions

    @pytest.mark.asyncio
    async def test_handle_broadcast_message_empty_data(self, manager: ConnectionManager, client: WSClient) -> None:
        """Test handling broadcast message with empty data."""
        from bff_service.api.websocket.routes import handle_message

        message = {"type": "broadcast", "data": {}}

        # Should handle gracefully
        await handle_message(client, message, manager)

        # Should receive acknowledgment
        mock_websocket = client.websocket
        assert mock_websocket.send_text.called


# ================================================================================
# Connection Manager Cleanup
# ================================================================================


class TestConnectionManagerCleanup:
    """Tests for connection manager cleanup operations."""

    @pytest.mark.asyncio
    async def test_cleanup_all_connections(self, manager: ConnectionManager, mock_user: CurrentUser) -> None:
        """Test cleaning up all connections."""
        # Create multiple connections
        for i in range(3):
            ws = MagicMock(spec=WebSocket)
            ws.accept = AsyncMock()
            ws.send_text = AsyncMock()
            await manager.connect(ws, mock_user)

        assert manager.active_connections == 3

        # Disconnect all
        connections = list(manager._connections.keys())
        for conn_id in connections:
            await manager.disconnect(conn_id)

        assert manager.active_connections == 0

    @pytest.mark.asyncio
    async def test_cleanup_removes_orphaned_subscriptions(self, manager: ConnectionManager, mock_websocket: WebSocket, mock_user: CurrentUser) -> None:
        """Test that disconnecting removes orphaned subscriptions."""
        client = await manager.connect(mock_websocket, mock_user)

        # Subscribe to multiple topics
        for i in range(3):
            manager.subscribe(client.id, f"topic_{i}")

        # Verify subscriptions exist
        for i in range(3):
            assert f"topic_{i}" in manager._topic_subscriptions

        # Disconnect
        await manager.disconnect(client.id)

        # Topics may still exist but should have no subscribers
        # The current implementation doesn't remove empty topics
        for i in range(3):
            if f"topic_{i}" in manager._topic_subscriptions:
                assert len(manager._topic_subscriptions[f"topic_{i}"]) == 0


# ================================================================================
# WebSocket Endpoint Auth Tests
# ================================================================================


class TestWebSocketEndpointAuth:
    """Tests para la autenticación del endpoint WebSocket via primer mensaje."""

    @pytest.fixture
    def test_app(self):
        """Crea una app FastAPI mínima con el router WebSocket."""
        from fastapi import FastAPI
        from bff_service.api.websocket.routes import router as ws_router

        app = FastAPI()
        app.include_router(ws_router, prefix="/api/v1")
        return app

    @pytest.fixture
    def ws_client(self, test_app, reset_manager):
        """TestClient con el router WebSocket."""
        from starlette.testclient import TestClient

        return TestClient(test_app, raise_server_exceptions=False)

    def test_auth_invalid_json_closes_1008(self, ws_client) -> None:
        """JSON inválido como primer mensaje → close(1008)."""
        with pytest.raises(WebSocketDisconnect) as exc_info:
            with ws_client.websocket_connect("/api/v1/ws") as ws:
                ws.send_text("not-valid-json")
                ws.receive_text()
        assert exc_info.value.code == 1008

    def test_auth_wrong_type_closes_1008(self, ws_client) -> None:
        """Auth message con type incorrecto → close(1008)."""
        with pytest.raises(WebSocketDisconnect) as exc_info:
            with ws_client.websocket_connect("/api/v1/ws") as ws:
                ws.send_json({"type": "ping", "token": "__REDACTADO_TOKEN__"})
                ws.receive_text()
        assert exc_info.value.code == 1008

    def test_auth_missing_token_closes_1008(self, ws_client) -> None:
        """Auth message sin campo token → close(1008)."""
        with pytest.raises(WebSocketDisconnect) as exc_info:
            with ws_client.websocket_connect("/api/v1/ws") as ws:
                ws.send_json({"type": "auth"})
                ws.receive_text()
        assert exc_info.value.code == 1008

    def test_auth_invalid_token_closes_1008(self, ws_client) -> None:
        """Auth message con JWT inválido → close(1008)."""
        with pytest.raises(WebSocketDisconnect) as exc_info:
            with ws_client.websocket_connect("/api/v1/ws") as ws:
                ws.send_json({"type": "auth", "token": "invalid_jwt_token_xyz"})
                ws.receive_text()
        assert exc_info.value.code == 1008

    def test_auth_valid_token_connects(self, ws_client) -> None:
        """Auth message con token válido → recibe 'connected' + 'welcome'."""
        mock_payload = MagicMock(
            sub=UUID("00000000-0000-0000-0000-000000000001"),
            tenant_id=UUID("00000000-0000-0000-0000-000000000001"),
            email="test@example.com",
            role="user",
        )

        with patch("bff_service.api.websocket.routes.JWTService") as mock_jwt_class:
            mock_jwt_class.return_value.decode_token.return_value = mock_payload

            with ws_client.websocket_connect("/api/v1/ws") as ws:
                ws.send_json({"type": "auth", "token": "__REDACTADO_AUTHORIZATION_DE_MICROSERVICES_BFF__"})
                msg1 = ws.receive_json()
                msg2 = ws.receive_json()

        assert msg1["type"] == "connected"
        assert msg2["type"] == "welcome"

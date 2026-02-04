"""WebSocket connection manager for real-time updates.

Manages WebSocket connections, broadcasts messages to connected clients,
and handles connection lifecycle.
"""

import asyncio
import json
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from fastapi import WebSocket, WebSocketDisconnect
from structlog import get_logger

from bff_service.api.dependencies import CurrentUser

logger = get_logger(__name__)


@dataclass
class WSClient:
    """WebSocket client connection."""

    id: str
    websocket: WebSocket
    user_id: str
    tenant_id: str
    connected_at: datetime
    subscriptions: set[str] = field(default_factory=set)

    async def send(self, data: dict[str, Any]) -> None:
        """Send JSON data to client.

        Args:
            data: Data to send
        """
        try:
            await self.websocket.send_text(json.dumps(data))
        except Exception as e:
            logger.warning(
                "Failed to send to WebSocket client",
                client_id=self.id,
                user_id=self.user_id,
                error=str(e),
            )
            raise


class ConnectionManager:
    """Manages WebSocket connections and broadcasting.

    Maintains separate registries for:
    - All active connections
    - User-specific connections (for multi-client sync)
    - Topic-based subscriptions
    """

    def __init__(self) -> None:
        """Initialize connection manager."""
        # All active connections
        self._connections: dict[str, WSClient] = {}

        # User connections (user_id -> set of connection_ids)
        self._user_connections: dict[str, set[str]] = {}

        # Topic subscriptions (topic -> set of connection_ids)
        self._topic_subscriptions: dict[str, set[str]] = {}

    @property
    def active_connections(self) -> int:
        """Get number of active connections.

        Returns:
            Number of active WebSocket connections
        """
        return len(self._connections)

    async def connect(
        self,
        websocket: WebSocket,
        user: CurrentUser,
    ) -> WSClient:
        """Accept and register a new WebSocket connection.

        Args:
            websocket: WebSocket connection
            user: Authenticated user

        Returns:
            WSClient instance
        """
        # Accept connection
        await websocket.accept()

        # Create client instance
        client_id = str(uuid4())
        client = WSClient(
            id=client_id,
            websocket=websocket,
            user_id=str(user.user_id),
            tenant_id=str(user.tenant_id),
            connected_at=datetime.now(UTC),
        )

        # Register connection
        self._connections[client_id] = client

        # Register user connection
        user_id_str = str(user.user_id)
        if user_id_str not in self._user_connections:
            self._user_connections[user_id_str] = set()
        self._user_connections[user_id_str].add(client_id)

        logger.info(
            "WebSocket client connected",
            client_id=client_id,
            user_id=user_id_str,
            total_connections=self.active_connections,
        )

        # Send welcome message
        await client.send(
            {
                "type": "connected",
                "client_id": client_id,
                "connected_at": client.connected_at.isoformat(),
            }
        )

        return client

    async def disconnect(self, client_id: str) -> None:
        """Disconnect and cleanup a WebSocket client.

        Args:
            client_id: Client connection ID
        """
        client = self._connections.get(client_id)
        if not client:
            return

        user_id = client.user_id

        # Remove from all registries
        self._connections.pop(client_id, None)

        # Remove from user connections
        if user_id in self._user_connections:
            self._user_connections[user_id].discard(client_id)
            if not self._user_connections[user_id]:
                del self._user_connections[user_id]

        # Remove from all subscriptions
        for topic_subs in self._topic_subscriptions.values():
            topic_subs.discard(client_id)

        logger.info(
            "WebSocket client disconnected",
            client_id=client_id,
            user_id=user_id,
            remaining_connections=self.active_connections,
        )

    def subscribe(self, client_id: str, topic: str) -> None:
        """Subscribe a client to a topic.

        Args:
            client_id: Client connection ID
            topic: Topic to subscribe to
        """
        client = self._connections.get(client_id)
        if not client:
            return

        # Add to topic subscriptions
        if topic not in self._topic_subscriptions:
            self._topic_subscriptions[topic] = set()
        self._topic_subscriptions[topic].add(client_id)

        # Track in client
        client.subscriptions.add(topic)

        logger.debug(
            "Client subscribed to topic",
            client_id=client_id,
            topic=topic,
            total_subscriptions=len(client.subscriptions),
        )

    def unsubscribe(self, client_id: str, topic: str) -> None:
        """Unsubscribe a client from a topic.

        Args:
            client_id: Client connection ID
            topic: Topic to unsubscribe from
        """
        client = self._connections.get(client_id)
        if not client:
            return

        # Remove from topic subscriptions
        if topic in self._topic_subscriptions:
            self._topic_subscriptions[topic].discard(client_id)
            if not self._topic_subscriptions[topic]:
                del self._topic_subscriptions[topic]

        # Remove from client
        client.subscriptions.discard(topic)

        logger.debug(
            "Client unsubscribed from topic",
            client_id=client_id,
            topic=topic,
        )

    async def send_to_client(
        self, client_id: str, data: dict[str, Any]
    ) -> bool:
        """Send data to a specific client.

        Args:
            client_id: Client connection ID
            data: Data to send

        Returns:
            True if sent successfully, False otherwise
        """
        client = self._connections.get(client_id)
        if not client:
            return False

        try:
            await client.send(data)
            return True
        except Exception as e:
            logger.warning(
                "Failed to send to client",
                client_id=client_id,
                error=str(e),
            )
            await self.disconnect(client_id)
            return False

    async def broadcast_to_user(
        self, user_id: str, data: dict[str, Any], exclude_client: str | None = None
    ) -> int:
        """Broadcast data to all connections for a specific user.

        Args:
            user_id: User ID to broadcast to
            data: Data to broadcast
            exclude_client: Client ID to exclude from broadcast

        Returns:
            Number of clients the data was sent to
        """
        user_id_str = str(user_id)
        client_ids = self._user_connections.get(user_id_str, set())

        sent_count = 0
        failed_clients = []

        for client_id in client_ids:
            if exclude_client and client_id == exclude_client:
                continue

            success = await self.send_to_client(client_id, data)
            if success:
                sent_count += 1
            else:
                failed_clients.append(client_id)

        logger.debug(
            "Broadcast to user completed",
            user_id=user_id_str,
            sent_count=sent_count,
            failed=len(failed_clients),
        )

        return sent_count

    async def broadcast_to_topic(
        self, topic: str, data: dict[str, Any]
    ) -> int:
        """Broadcast data to all subscribers of a topic.

        Args:
            topic: Topic to broadcast to
            data: Data to broadcast

        Returns:
            Number of clients the data was sent to
        """
        client_ids = self._topic_subscriptions.get(topic, set())

        sent_count = 0
        failed_clients = []

        for client_id in list(client_ids):
            success = await self.send_to_client(client_id, data)
            if success:
                sent_count += 1
            else:
                failed_clients.append(client_id)
                client_ids.discard(client_id)

        logger.debug(
            "Broadcast to topic completed",
            topic=topic,
            sent_count=sent_count,
            failed=len(failed_clients),
        )

        return sent_count

    async def broadcast_to_all(self, data: dict[str, Any]) -> int:
        """Broadcast data to all connected clients.

        Args:
            data: Data to broadcast

        Returns:
            Number of clients the data was sent to
        """
        sent_count = 0
        failed_clients = []

        for client_id in list(self._connections.keys()):
            success = await self.send_to_client(client_id, data)
            if success:
                sent_count += 1
            else:
                failed_clients.append(client_id)

        logger.debug(
            "Broadcast to all completed",
            sent_count=sent_count,
            failed=len(failed_clients),
        )

        return sent_count

    def get_user_connections(self, user_id: str) -> list[str]:
        """Get all connection IDs for a specific user.

        Args:
            user_id: User ID

        Returns:
            List of connection IDs
        """
        return list(self._user_connections.get(str(user_id), set()))

    def get_connection_info(self, client_id: str) -> dict[str, Any] | None:
        """Get information about a connection.

        Args:
            client_id: Client connection ID

        Returns:
            Connection info or None if not found
        """
        client = self._connections.get(client_id)
        if not client:
            return None

        return {
            "client_id": client.id,
            "user_id": client.user_id,
            "tenant_id": client.tenant_id,
            "connected_at": client.connected_at.isoformat(),
            "subscriptions": list(client.subscriptions),
        }

    def get_stats(self) -> dict[str, Any]:
        """Get connection manager statistics.

        Returns:
            Statistics dictionary
        """
        return {
            "total_connections": self.active_connections,
            "total_users": len(self._user_connections),
            "total_topics": len(self._topic_subscriptions),
            "connections_per_user": {
                user_id: len(conns) for user_id, conns in self._user_connections.items()
            },
            "subscribers_per_topic": {
                topic: len(subs) for topic, subs in self._topic_subscriptions.items()
            },
        }


# Global connection manager instance
_manager: ConnectionManager | None = None


def get_connection_manager() -> ConnectionManager:
    """Get the global connection manager instance.

    Returns:
        ConnectionManager singleton
    """
    global _manager
    if _manager is None:
        _manager = ConnectionManager()
    return _manager


def reset_connection_manager() -> None:
    """Reset the global connection manager instance.

    This is primarily intended for testing to ensure clean state
    between tests. In production, this should not be called.

    WARNING: This will disconnect all active WebSocket connections.
    """
    global _manager
    _manager = None


__all__ = ["ConnectionManager", "WSClient", "get_connection_manager", "reset_connection_manager"]

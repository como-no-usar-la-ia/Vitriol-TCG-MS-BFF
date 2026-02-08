"""WebSocket connection manager for real-time updates.

Manages WebSocket connections, broadcasts messages to connected clients,
and handles connection lifecycle with proactive heartbeat and metrics.
"""

import asyncio
import json
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any
from uuid import UUID, uuid4

from fastapi import WebSocket, WebSocketDisconnect
from structlog import get_logger

from bff_service.api.dependencies import CurrentUser

if TYPE_CHECKING:
    from bff_service.config import Settings

logger = get_logger(__name__)


@dataclass
class WSClient:
    """WebSocket client connection with metrics tracking."""

    id: str
    websocket: WebSocket
    user_id: str
    tenant_id: str
    connected_at: datetime
    subscriptions: set[str] = field(default_factory=set)

    # Connection metrics
    messages_sent: int = 0
    messages_received: int = 0
    bytes_sent: int = 0
    bytes_received: int = 0

    # Heartbeat tracking
    last_ping_at: float | None = None
    last_pong_at: float | None = None
    last_activity_at: float | None = None

    @property
    def connection_duration_seconds(self) -> float:
        """Get connection duration in seconds."""
        return time.time() - self.connected_at.timestamp()

    @property
    def is_alive(self) -> bool:
        """Check if client is responsive (pong within timeout)."""
        # If we've received a pong recently, consider it alive
        if self.last_pong_at is not None:
            return (time.time() - self.last_pong_at) < 120  # 2 minutes default timeout
        # No pong yet, check if recently active
        if self.last_activity_at is not None:
            return (time.time() - self.last_activity_at) < 120
        # Connection established recently, assume alive
        return self.connection_duration_seconds < 120

    async def send(self, data: dict[str, Any]) -> bool:
        """Send JSON data to client.

        Args:
            data: Data to send

        Returns:
            True if sent successfully, False otherwise
        """
        try:
            message = json.dumps(data)
            await self.websocket.send_text(message)

            # Update metrics
            self.messages_sent += 1
            self.bytes_sent += len(message.encode())
            self.last_activity_at = time.time()

            return True
        except Exception as e:
            logger.warning(
                "Failed to send to WebSocket client",
                client_id=self.id,
                user_id=self.user_id,
                error=str(e),
            )
            return False

    def record_message_received(self, message: str) -> None:
        """Record received message metrics.

        Args:
            message: Raw message received
        """
        self.messages_received += 1
        self.bytes_received += len(message.encode())
        self.last_activity_at = time.time()

    def record_pong(self) -> None:
        """Record a pong response from client."""
        self.last_pong_at = time.time()
        self.last_activity_at = time.time()

    def to_dict(self) -> dict[str, Any]:
        """Convert client to dictionary representation.

        Returns:
            Dictionary with client info
        """
        return {
            "client_id": self.id,
            "user_id": self.user_id,
            "tenant_id": self.tenant_id,
            "connected_at": self.connected_at.isoformat(),
            "connection_duration_seconds": round(self.connection_duration_seconds, 2),
            "subscriptions": list(self.subscriptions),
            "messages_sent": self.messages_sent,
            "messages_received": self.messages_received,
            "bytes_sent": self.bytes_sent,
            "bytes_received": self.bytes_received,
            "is_alive": self.is_alive,
        }


class ConnectionManager:
    """Manages WebSocket connections and broadcasting.

    Maintains separate registries for:
    - All active connections
    - User-specific connections (for multi-client sync)
    - Topic-based subscriptions

    Features:
    - Proactive heartbeat/pong for connection health
    - Connection metrics (duration, messages, bytes)
    - Automatic cleanup of dead connections
    """

    def __init__(self, settings: "Settings | None" = None) -> None:
        """Initialize connection manager.

        Args:
            settings: Optional BFF settings. If not provided, uses default heartbeat values.
        """
        # All active connections
        self._connections: dict[str, WSClient] = {}

        # User connections (user_id -> set of connection_ids)
        self._user_connections: dict[str, set[str]] = {}

        # Topic subscriptions (topic -> set of connection_ids)
        self._topic_subscriptions: dict[str, set[str]] = {}

        # Heartbeat task
        self._heartbeat_task: asyncio.Task[None] | None = None
        self._heartbeat_running = False

        # Load heartbeat settings
        if settings is not None:
            self._heartbeat_interval = settings.ws_heartbeat_interval_seconds
            self._heartbeat_timeout = settings.ws_heartbeat_timeout_seconds
        else:
            # Default values for backward compatibility
            self._heartbeat_interval = 60
            self._heartbeat_timeout = 120

    async def start_heartbeat(self) -> None:
        """Start the heartbeat background task.

        Sends periodic pings to all clients and disconnects unresponsive ones.
        """
        if self._heartbeat_running:
            return

        self._heartbeat_running = True
        self._heartbeat_task = asyncio.create_task(self._heartbeat_loop())
        logger.info("WebSocket heartbeat task started")

    async def stop_heartbeat(self) -> None:
        """Stop the heartbeat background task."""
        self._heartbeat_running = False
        if self._heartbeat_task:
            self._heartbeat_task.cancel()
            try:
                await self._heartbeat_task
            except asyncio.CancelledError:
                pass
            self._heartbeat_task = None
        logger.info("WebSocket heartbeat task stopped")

    async def _heartbeat_loop(self) -> None:
        """Background task that sends periodic pings to all clients.

        Runs until _heartbeat_running is set to False.
        """
        while self._heartbeat_running:
            try:
                await asyncio.sleep(self._heartbeat_interval)
                await self._send_heartbeats()
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error("Error in heartbeat loop", error=str(e))

    async def _send_heartbeats(self) -> None:
        """Send ping to all connected clients and cleanup dead ones.

        Clients that don't respond within self._heartbeat_timeout are disconnected.
        """
        if not self._connections:
            return

        dead_clients: list[str] = []
        now = time.time()

        for client_id, client in list(self._connections.items()):
            # Check if client is responsive
            if client.last_pong_at is not None:
                if (now - client.last_pong_at) > self._heartbeat_timeout:
                    dead_clients.append(client_id)
                    continue
            elif client.connection_duration_seconds > self._heartbeat_timeout:
                # Never sent a pong and connected too long
                dead_clients.append(client_id)
                continue

            # Send ping
            try:
                ping_data = {
                    "type": "ping",
                    "timestamp": datetime.now(UTC).isoformat(),
                }
                success = await client.send(ping_data)
                if success:
                    client.last_ping_at = now
                else:
                    dead_clients.append(client_id)
            except Exception as e:
                logger.warning(
                    "Failed to send heartbeat ping",
                    client_id=client_id,
                    error=str(e),
                )
                dead_clients.append(client_id)

        # Cleanup dead clients
        for client_id in dead_clients:
            logger.info(
                "Disconnecting unresponsive WebSocket client",
                client_id=client_id,
                reason="heartbeat_timeout",
            )
            await self.disconnect(client_id)

        if dead_clients:
            logger.info(
                "Heartbeat cleanup completed",
                dead_clients_count=len(dead_clients),
                remaining_connections=self.active_connections,
            )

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
        now = time.time()
        client = WSClient(
            id=client_id,
            websocket=websocket,
            user_id=str(user.user_id),
            tenant_id=str(user.tenant_id),
            connected_at=datetime.now(UTC),
            last_activity_at=now,
        )

        # Register connection
        self._connections[client_id] = client

        # Register user connection
        user_id_str = str(user.user_id)
        if user_id_str not in self._user_connections:
            self._user_connections[user_id_str] = set()
        self._user_connections[user_id_str].add(client_id)

        # Start heartbeat if not running
        if not self._heartbeat_running:
            await self.start_heartbeat()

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
                "heartbeat_interval": self._heartbeat_interval,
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

        # Stop heartbeat if no connections left
        if self.active_connections == 0 and self._heartbeat_running:
            await self.stop_heartbeat()

        logger.info(
            "WebSocket client disconnected",
            client_id=client_id,
            user_id=user_id,
            remaining_connections=self.active_connections,
            connection_duration_seconds=round(client.connection_duration_seconds, 2),
            messages_sent=client.messages_sent,
            messages_received=client.messages_received,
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

        success = await client.send(data)
        if not success:
            await self.disconnect(client_id)
        return success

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
        """Get information about a connection including metrics.

        Args:
            client_id: Client connection ID

        Returns:
            Connection info or None if not found
        """
        client = self._connections.get(client_id)
        if not client:
            return None

        return client.to_dict()

    def get_stats(self) -> dict[str, Any]:
        """Get connection manager statistics including metrics.

        Returns:
            Statistics dictionary with aggregated metrics
        """
        # Calculate aggregated metrics
        total_messages_sent = sum(c.messages_sent for c in self._connections.values())
        total_messages_received = sum(c.messages_received for c in self._connections.values())
        total_bytes_sent = sum(c.bytes_sent for c in self._connections.values())
        total_bytes_received = sum(c.bytes_received for c in self._connections.values())

        # Calculate connection durations
        durations = [c.connection_duration_seconds for c in self._connections.values()]
        avg_duration = sum(durations) / len(durations) if durations else 0

        # Count alive connections
        alive_count = sum(1 for c in self._connections.values() if c.is_alive)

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
            # New metrics
            "metrics": {
                "total_messages_sent": total_messages_sent,
                "total_messages_received": total_messages_received,
                "total_bytes_sent": total_bytes_sent,
                "total_bytes_received": total_bytes_received,
                "avg_connection_duration_seconds": round(avg_duration, 2),
                "alive_connections": alive_count,
                "dead_connections": self.active_connections - alive_count,
            },
            "heartbeat": {
                "running": self._heartbeat_running,
                "interval_seconds": self._heartbeat_interval,
                "timeout_seconds": self._heartbeat_timeout,
            },
        }

    def get_all_client_info(self) -> list[dict[str, Any]]:
        """Get info for all connected clients.

        Returns:
            List of client info dictionaries
        """
        return [client.to_dict() for client in self._connections.values()]

    async def handle_pong(self, client_id: str) -> None:
        """Handle a pong message from a client.

        Args:
            client_id: Client connection ID
        """
        client = self._connections.get(client_id)
        if client:
            client.record_pong()
            logger.debug(
                "Received pong from client",
                client_id=client_id,
                latency_ms=round(
                    (time.time() - client.last_ping_at) * 1000, 2
                ) if client.last_ping_at else None,
            )


# Global connection manager instance
_manager: ConnectionManager | None = None


def get_connection_manager(settings: "Settings | None" = None) -> ConnectionManager:
    """Get the global connection manager instance.

    Args:
        settings: Optional BFF settings. Only used on first call to initialize.

    Returns:
        ConnectionManager singleton
    """
    global _manager
    if _manager is None:
        _manager = ConnectionManager(settings)
    return _manager


def reset_connection_manager() -> None:
    """Reset the global connection manager instance.

    This is primarily intended for testing to ensure clean state
    between tests. In production, this should not be called.

    WARNING: This will disconnect all active WebSocket connections.
    """
    global _manager
    _manager = None


__all__ = [
    "ConnectionManager",
    "WSClient",
    "get_connection_manager",
    "reset_connection_manager",
]

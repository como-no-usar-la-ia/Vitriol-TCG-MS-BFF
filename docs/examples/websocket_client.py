"""
WebSocket Client with Automatic Reconnection and Exponential Backoff.

This example demonstrates how to implement a robust WebSocket client
that automatically reconnects with exponential backoff when the
connection is lost.

Usage:
    python websocket_client.py <token> [url]

Example:
    python websocket_client.py __REDACTADO_ACCESS_TOKEN__...
    python websocket_client.py $TOKEN ws://localhost:8000/ws
"""

import asyncio
import argparse
import json
import time
from typing import Any

import websockets
from websockets.exceptions import ConnectionClosed, ConnectionClosedError


# Configuration
DEFAULT_URL = "ws://localhost:8000/ws"
RECONNECT_DELAY_MIN = 1.0  # Initial delay in seconds
RECONNECT_DELAY_MAX = 60.0  # Maximum delay in seconds
RECONNECT_BACKOFF_FACTOR = 1.5  # Exponential backoff multiplier
PING_INTERVAL = 30.0  # Send ping every 30 seconds
PING_TIMEOUT = 10.0  # Wait for pong response
MESSAGE_QUEUE_SIZE = 1000  # Maximum messages to buffer while disconnected


class WebSocketClient:
    """WebSocket client with automatic reconnection."""

    def __init__(
        self,
        url: str,
        token: str,
        reconnect_delay_min: float = RECONNECT_DELAY_MIN,
        reconnect_delay_max: float = RECONNECT_DELAY_MAX,
        backoff_factor: float = RECONNECT_BACKOFF_FACTOR,
    ):
        """Initialize WebSocket client.

        Args:
            url: WebSocket URL
            token: JWT authentication token
            reconnect_delay_min: Minimum reconnection delay
            reconnect_delay_max: Maximum reconnection delay
            backoff_factor: Exponential backoff multiplier
        """
        self.url = f"{url}?token={token}" if "?token=" not in url else url
        self.reconnect_delay_min = reconnect_delay_min
        self.reconnect_delay_max = reconnect_delay_max
        self.backoff_factor = backoff_factor

        # Connection state
        self._websocket = None
        self._connected = False
        self._should_reconnect = True
        self._current_delay = reconnect_delay_min

        # Message handlers
        self._message_handlers: dict[str, list[callable]] = {}

        # Outgoing message queue (for messages sent while disconnected)
        self._message_queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(
            maxsize=MESSAGE_QUEUE_SIZE
        )

        # Ping task
        self._ping_task: asyncio.Task[None] | None = None

    def on(self, message_type: str, handler: callable) -> None:
        """Register a message handler.

        Args:
            message_type: Type of message to handle
            handler: Async callback function(message_data)
        """
        if message_type not in self._message_handlers:
            self._message_handlers[message_type] = []
        self._message_handlers[message_type].append(handler)

    async def _emit(self, message_type: str, data: dict[str, Any]) -> None:
        """Emit a message to all registered handlers.

        Args:
            message_type: Type of message
            data: Message data
        """
        handlers = self._message_handlers.get(message_type, [])
        for handler in handlers:
            try:
                if asyncio.iscoroutinefunction(handler):
                    await handler(data)
                else:
                    handler(data)
            except Exception as e:
                print(f"Error in message handler: {e}")

    async def send(self, message_type: str, data: dict[str, Any] | None = None) -> bool:
        """Send a message to the server.

        Args:
            message_type: Type of message to send
            data: Optional message data

        Returns:
            True if message was sent, False if queued (disconnected)
        """
        message = {"type": message_type, "data": data or {}}

        if self._connected and self._websocket:
            try:
                await self._websocket.send(json.dumps(message))
                return True
            except Exception as e:
                print(f"Failed to send message: {e}")
                # Queue for retry
                try:
                    self._message_queue.put_nowait(message)
                except asyncio.QueueFull:
                    print("Message queue full, dropping message")
                return False
        else:
            # Queue message for when connected
            try:
                self._message_queue.put_nowait(message)
            except asyncio.QueueFull:
                print("Message queue full, dropping message")
            return False

    async def connect(self) -> None:
        """Connect to WebSocket server with automatic reconnection."""
        self._should_reconnect = True

        while self._should_reconnect:
            try:
                print(f"Connecting to {self.url.split('?')[0]}...")

                async with websockets.connect(
                    self.url,
                    ping_interval=PING_INTERVAL,
                    ping_timeout=PING_TIMEOUT,
                ) as websocket:
                    self._websocket = websocket
                    self._connected = True
                    self._current_delay = self.reconnect_delay_min  # Reset delay

                    print("✅ Connected!")

                    # Start ping task
                    self._ping_task = asyncio.create_task(self._ping_loop())

                    # Emit connection event
                    await self._emit("connected", {})

                    # Send queued messages
                    await self._send_queued_messages()

                    # Message loop
                    async for message in websocket:
                        try:
                            data = json.loads(message)
                            await self._handle_message(data)
                        except json.JSONDecodeError as e:
                            print(f"Failed to parse message: {e}")
                        except Exception as e:
                            print(f"Error handling message: {e}")

            except (ConnectionClosed, ConnectionClosedError) as e:
                print(f"❌ Connection closed: {e}")
            except Exception as e:
                print(f"❌ Connection error: {e}")
            finally:
                self._connected = False
                self._websocket = None

                # Cancel ping task
                if self._ping_task:
                    self._ping_task.cancel()
                    try:
                        await self._ping_task
                    except asyncio.CancelledError:
                        pass
                    self._ping_task = None

                await self._emit("disconnected", {})

            # Reconnection delay with exponential backoff
            if self._should_reconnect:
                print(
                    f"Reconnecting in {self._current_delay:.1f} seconds... "
                    f"(max delay: {self.reconnect_delay_max}s)"
                )
                await asyncio.sleep(self._current_delay)

                # Increase delay for next attempt
                self._current_delay = min(
                    self._current_delay * self.backoff_factor,
                    self.reconnect_delay_max,
                )

    async def disconnect(self) -> None:
        """Disconnect from server and stop reconnection."""
        print("Disconnecting...")
        self._should_reconnect = False

        if self._websocket:
            await self._websocket.close()

        if self._ping_task:
            self._ping_task.cancel()
            try:
                await self._ping_task
            except asyncio.CancelledError:
                pass

    async def _handle_message(self, data: dict[str, Any]) -> None:
        """Handle incoming message from server.

        Args:
            data: Message data
        """
        msg_type = data.get("type")
        payload = data.get("data", {})

        print(f"📨 Received: {msg_type}")

        # Handle special message types
        if msg_type == "ping":
            # Respond to server ping with pong
            await self.send("pong", {"timestamp": payload.get("timestamp")})
        elif msg_type == "pong":
            # Server pong response (for our pings)
            print("🏓 Pong received")
        elif msg_type == "error":
            print(f"❌ Server error: {payload.get('message', 'Unknown error')}")
        else:
            # Emit to registered handlers
            await self._emit(msg_type, payload)

    async def _ping_loop(self) -> None:
        """Send periodic ping messages to server."""
        while self._connected:
            try:
                await asyncio.sleep(PING_INTERVAL)
                if self._connected:
                    await self.send("ping", {"timestamp": time.time()})
            except asyncio.CancelledError:
                break
            except Exception as e:
                print(f"Ping error: {e}")

    async def _send_queued_messages(self) -> None:
        """Send all queued messages."""
        while not self._message_queue.empty():
            try:
                message = self._message_queue.get_nowait()
                await self._websocket.send(json.dumps(message))
                print(f"📤 Sent queued message: {message['type']}")
            except asyncio.QueueEmpty:
                break
            except Exception as e:
                print(f"Failed to send queued message: {e}")
                break


# ================================================================================
# Example Usage
# ================================================================================


async def main() -> None:
    """Example usage of WebSocket client."""
    parser = argparse.ArgumentParser(
        description="WebSocket client with automatic reconnection"
    )
    parser.add_argument("token", help="JWT authentication token")
    parser.add_argument("url", nargs="?", default=DEFAULT_URL, help="WebSocket URL")
    args = parser.parse_args()

    # Create client
    client = WebSocketClient(args.url, args.token)

    # Register message handlers
    @client.on("connected")
    async def on_connected(data: dict) -> None:
        """Handle connection established."""
        print("🎉 Connected to server!")
        print(f"   Client ID: {data.get('client_id', 'N/A')}")
        print(f"   Heartbeat interval: {data.get('heartbeat_interval', 'N/A')}s")

    @client.on("welcome")
    async def on_welcome(data: dict) -> None:
        """Handle welcome message."""
        print(f"👋 Welcome! User ID: {data.get('user_id', 'N/A')}")
        print(f"   Message: {data.get('message', '')}")

    @client.on("inventory_update")
    async def on_inventory_update(data: dict) -> None:
        """Handle inventory update."""
        print("📦 Inventory updated:")
        for key, value in data.items():
            print(f"   {key}: {value}")

    @client.on("location_update")
    async def on_location_update(data: dict) -> None:
        """Handle location update."""
        print("📍 Location updated:")
        for key, value in data.items():
            print(f"   {key}: {value}")

    @client.on("subscribed")
    async def on_subscribed(data: dict) -> None:
        """Handle subscription confirmation."""
        print(f"✅ Subscribed to: {data.get('topic', 'unknown')}")

    @client.on("unsubscribed")
    async def on_unsubscribed(data: dict) -> None:
        """Handle unsubscription confirmation."""
        print(f"❌ Unsubscribed from: {data.get('topic', 'unknown')}")

    @client.on("disconnected")
    async def on_disconnected(data: dict) -> None:
        """Handle disconnection."""
        print("🔌 Disconnected from server")

    # Start connection in background
    connect_task = asyncio.create_task(client.connect())

    # Subscribe to topics after a __REDACTADO_INTERNAL_API_SECRET__ delay
    await asyncio.sleep(1)
    await client.send("subscribe", {"topic": "inventory"})
    await client.send("subscribe", {"topic": "locations"})

    print("\n🎮 Client running. Press Ctrl+C to disconnect.\n")

    try:
        # Keep running until interrupted
        await connect_task
    except KeyboardInterrupt:
        print("\n🛑 Shutting down...")
        await client.disconnect()


if __name__ == "__main__":
    asyncio.run(main())

"""Tests for NATS WebSocket broadcast consumer."""

import json
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock, patch, PropertyMock

import pytest

from bff_service.nats.consumer import (
    WebSocketBroadcastConsumer,
    CONSUMER_NAME,
    STREAM,
    EVENT_SUBJECTS,
)


# ================================================================================
# Fixtures
# ================================================================================


@pytest.fixture
def mock_js():
    """Create a mock JetStreamContext."""
    js = MagicMock()
    return js


@pytest.fixture
def reset_manager():
    """Reset connection manager before each test."""
    from bff_service.api.websocket.manager import reset_connection_manager
    reset_connection_manager()
    yield
    reset_connection_manager()


@pytest.fixture
def consumer(mock_js):
    """Create a consumer instance."""
    return WebSocketBroadcastConsumer(mock_js)


# ================================================================================
# Consumer Init Tests
# ================================================================================


class TestWebSocketBroadcastConsumerInit:
    """Tests for WebSocketBroadcastConsumer initialization."""

    def test_consumer_init(self, consumer: WebSocketBroadcastConsumer) -> None:
        """Test consumer initialization."""
        assert consumer._consumer_name == CONSUMER_NAME
        assert consumer._running is False
        assert consumer._messages_processed == 0
        assert consumer._messages_failed == 0
        assert consumer._broadcasts_sent == 0

    def test_consumer_custom_name(self, mock_js) -> None:
        """Test consumer with custom name."""
        custom_name = "custom-consumer"
        consumer = WebSocketBroadcastConsumer(mock_js, consumer_name=custom_name)
        assert consumer._consumer_name == custom_name


# ================================================================================
# Consumer Start/Stop Tests
# ================================================================================


class TestConsumerLifecycle:
    """Tests for consumer start and stop operations."""

    @pytest.mark.asyncio
    async def test_consumer_start_creates_subscription(self, mock_js) -> None:
        """Test that start creates a pull subscription."""
        # Setup mock
        mock_sub = AsyncMock()
        mock_sub.fetch = AsyncMock(return_value=[])
        mock_js.pull_subscribe = AsyncMock(return_value=mock_sub)

        consumer = WebSocketBroadcastConsumer(mock_js)

        # Start consumer (will exit immediately due to empty fetch)
        start_task = asyncio.create_task(consumer.start())
        # Give it time to start
        await asyncio.sleep(0.1)
        # Stop consumer
        await consumer.stop()
        try:
            await asyncio.wait_for(start_task, timeout=1.0)
        except asyncio.TimeoutError:
            start_task.cancel()

        # Verify subscription was created
        mock_js.pull_subscribe.assert_called_once()
        call_args = mock_js.pull_subscribe.call_args
        assert call_args[1]["durable"] == CONSUMER_NAME
        assert call_args[1]["stream"] == STREAM

    @pytest.mark.asyncio
    async def test_consumer_stop(self, consumer: WebSocketBroadcastConsumer) -> None:
        """Test stopping the consumer."""
        # Setup mock subscription
        consumer._subscription = AsyncMock()
        consumer._subscription.unsubscribe = AsyncMock()

        await consumer.stop()

        assert consumer._running is False
        consumer._subscription.unsubscribe.assert_called_once()


# ================================================================================
# Message Processing Tests
# ================================================================================


class TestMessageProcessing:
    """Tests for message processing and broadcasting."""

    @pytest.fixture
    def mock_manager(self, reset_manager):
        """Get connection manager."""
        from bff_service.api.websocket.manager import get_connection_manager
        return get_connection_manager()

    @pytest.mark.asyncio
    async def test_process_library_item_added_event(
        self, consumer: WebSocketBroadcastConsumer, mock_manager, reset_manager
    ) -> None:
        """Test processing library item_added event."""
        # Create mock message
        msg = MagicMock()
        event_data = {
            "event_type": "evt.library.item_added.v1",
            "user_id": "user-123",
            "tenant_id": "tenant-456",
            "payload": {
                "item_id": "item-789",
                "card_name": "Lightning Bolt",
            },
            "occurred_at": datetime.now(UTC).isoformat(),
            "correlation_id": "corr-123",
        }
        msg.data = json.dumps(event_data).encode()
        msg.subject = "evt.library.item_added.v1"
        msg.ack = AsyncMock()

        # Mock broadcast to return 1 recipient (must be async)
        mock_broadcast = AsyncMock(return_value=1)
        with patch.object(mock_manager, "broadcast_to_user", mock_broadcast):
            await consumer._process_message(msg)

        # Verify message was acknowledged
        msg.ack.assert_called_once()

        # Verify metrics
        assert consumer._messages_processed == 1
        assert consumer._broadcasts_sent == 1

    @pytest.mark.asyncio
    async def test_process_catalog_resolved_event(
        self, consumer: WebSocketBroadcastConsumer, mock_manager, reset_manager
    ) -> None:
        """Test processing catalog resolved event."""
        msg = MagicMock()
        event_data = {
            "event_type": "evt.catalog.resolved.v1",
            "user_id": "user-123",
            "tenant_id": "tenant-456",
            "payload": {
                "card_id": "card-abc",
            },
            "occurred_at": datetime.now(UTC).isoformat(),
        }
        msg.data = json.dumps(event_data).encode()
        msg.subject = "evt.catalog.resolved.v1"
        msg.ack = AsyncMock()

        mock_broadcast = AsyncMock(return_value=2)
        with patch.object(mock_manager, "broadcast_to_user", mock_broadcast):
            await consumer._process_message(msg)

        msg.ack.assert_called_once()
        assert consumer._broadcasts_sent == 2

    @pytest.mark.asyncio
    async def test_process_event_without_user_id(
        self, consumer: WebSocketBroadcastConsumer, reset_manager
    ) -> None:
        """Test processing event without user_id gets acked but skipped."""
        msg = MagicMock()
        event_data = {
            "event_type": "evt.library.item_added.v1",
            "user_id": None,  # No user_id
            "tenant_id": "tenant-456",
            "payload": {},
        }
        msg.data = json.dumps(event_data).encode()
        msg.subject = "evt.library.item_added.v1"
        msg.ack = AsyncMock()

        await consumer._process_message(msg)

        # Should be acked but not broadcast, not counted as processed
        msg.ack.assert_called_once()
        assert consumer._messages_processed == 0  # Skipped events aren't counted
        assert consumer._broadcasts_sent == 0

    @pytest.mark.asyncio
    async def test_process_uninteresting_event(
        self, consumer: WebSocketBroadcastConsumer, reset_manager
    ) -> None:
        """Test processing event not in our subject list."""
        msg = MagicMock()
        event_data = {
            "event_type": "evt.unknown.event.v1",
            "user_id": "user-123",
            "tenant_id": "tenant-456",
            "payload": {},
        }
        msg.data = json.dumps(event_data).encode()
        msg.subject = "evt.unknown.event.v1"
        msg.ack = AsyncMock()

        await consumer._process_message(msg)

        # Should be acked but not counted as processed
        msg.ack.assert_called_once()
        assert consumer._messages_processed == 0

    @pytest.mark.asyncio
    async def test_process_event_with_error(
        self, consumer: WebSocketBroadcastConsumer, reset_manager
    ) -> None:
        """Test processing event that raises an error."""
        msg = MagicMock()
        msg.data = b"invalid json"
        msg.subject = "evt.library.item_added.v1"
        msg.nak = AsyncMock()

        await consumer._process_message(msg)

        # Should be nacked
        msg.nak.assert_called_once_with(delay=5)
        assert consumer._messages_failed == 1


# ================================================================================
# WebSocket Message Conversion Tests
# ================================================================================


class TestEventToWSMessage:
    """Tests for event to WebSocket message conversion."""

    def test_library_item_added_to_ws_message(self, consumer: WebSocketBroadcastConsumer) -> None:
        """Test converting library item_added event to WS message."""
        event_data = {
            "event_type": "evt.library.item_added.v1",
            "payload": {"item_id": "item-123"},
            "occurred_at": "2024-01-01T00:00:00Z",
            "correlation_id": "corr-456",
        }

        ws_message = consumer._event_to_ws_message("evt.library.item_added.v1", event_data)

        assert ws_message["type"] == "inventory_update"
        assert ws_message["event_type"] == "evt.library.item_added.v1"
        assert ws_message["data"] == {"item_id": "item-123"}
        assert ws_message["timestamp"] == "2024-01-01T00:00:00Z"
        assert ws_message["correlation_id"] == "corr-456"

    def test_location_created_to_ws_message(self, consumer: WebSocketBroadcastConsumer) -> None:
        """Test converting location_created event to WS message."""
        event_data = {
            "event_type": "evt.library.location_created.v1",
            "payload": {"location_id": "loc-123"},
            "occurred_at": "2024-01-01T00:00:00Z",
        }

        ws_message = consumer._event_to_ws_message("evt.library.location_created.v1", event_data)

        assert ws_message["type"] == "location_update"

    def test_unknown_event_to_ws_message(self, consumer: WebSocketBroadcastConsumer) -> None:
        """Test converting unknown event to WS message."""
        event_data = {
            "event_type": "evt.unknown.event.v1",
            "payload": {},
            "occurred_at": "2024-01-01T00:00:00Z",
        }

        ws_message = consumer._event_to_ws_message("evt.unknown.event.v1", event_data)

        assert ws_message["type"] == "event"


# ================================================================================
# Metrics Tests
# ================================================================================


class TestConsumerMetrics:
    """Tests for consumer metrics."""

    def test_get_metrics(self, consumer: WebSocketBroadcastConsumer) -> None:
        """Test getting consumer metrics."""
        consumer._messages_processed = 100
        consumer._messages_failed = 5
        consumer._broadcasts_sent = 95
        consumer._last_processed_at = datetime.now(UTC)

        metrics = consumer.get_metrics()

        assert metrics["consumer_name"] == CONSUMER_NAME
        assert metrics["stream"] == STREAM
        assert metrics["subjects_count"] == len(EVENT_SUBJECTS)
        assert metrics["messages_processed"] == 100
        assert metrics["messages_failed"] == 5
        assert metrics["broadcasts_sent"] == 95
        assert metrics["is_running"] is False
        assert metrics["last_processed_at"] is not None


# Import asyncio at module level for tests
import asyncio

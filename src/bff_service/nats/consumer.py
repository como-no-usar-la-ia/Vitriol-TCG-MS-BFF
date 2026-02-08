"""NATS JetStream consumer for broadcasting events to WebSocket clients.

Listens to events from Library and Catalog services and retransmits them
to connected WebSocket clients based on user_id and tenant_id.
"""

import asyncio
import json
import logging
from datetime import datetime, timezone
from typing import Any

from nats.js import JetStreamContext
from nats.js.api import ConsumerConfig, AckPolicy, DeliverPolicy
from nats.js.errors import NotFoundError
from structlog import get_logger

from bff_service.api.websocket.manager import get_connection_manager
from bff_service.config import get_settings

logger = get_logger(__name__)

# Event subjects we subscribe to
EVENT_SUBJECTS = [
    "evt.library.item_added.v1",
    "evt.library.item_updated.v1",
    "evt.library.item_removed.v1",
    "evt.library.location_created.v1",
    "evt.library.location_updated.v1",
    "evt.library.location_removed.v1",
    "evt.catalog.resolved.v1",
    "evt.ingest.accepted.v1",
]

STREAM = "S_EVT"
CONSUMER_NAME = "bff-websocket-broadcaster"


class WebSocketBroadcastConsumer:
    """JetStream consumer that broadcasts events to WebSocket clients.

    Listens to events from backend services and retransmits them
    to connected WebSocket clients based on user_id and tenant_id.
    """

    def __init__(
        self,
        js: JetStreamContext,
        consumer_name: str = CONSUMER_NAME,
    ) -> None:
        """Initialize consumer.

        Args:
            js: JetStream context
            consumer_name: Consumer name for durable subscription
        """
        self._js = js
        self._consumer_name = consumer_name
        self._subscription = None
        self._running = False

        # Metrics tracking
        self._messages_processed = 0
        self._messages_failed = 0
        self._broadcasts_sent = 0
        self._last_processed_at: datetime | None = None

    async def start(self) -> None:
        """Start the consumer.

        Creates/updates durable consumer and begins fetching messages.
        """
        from bff_service.config import get_settings

        settings = get_settings()

        # Configure durable consumer
        config = ConsumerConfig(
            durable_name=self._consumer_name,
            ack_policy=AckPolicy.EXPLICIT,
            max_deliver=3,  # Retries before DLQ
            ack_wait=10,  # 10 seconds to process (fast - just broadcasting)
            deliver_policy=DeliverPolicy.ALL,
            filter_subject=">",  # Subscribe to all events
        )

        # Subscribe to stream with pull-based consumer
        try:
            self._subscription = await self._js.pull_subscribe(
                subject=">",  # All events in stream
                durable=self._consumer_name,
                stream=STREAM,
                config=config,
            )
        except NotFoundError:
            logger.error(
                "Stream not found",
                stream=STREAM,
                error="Stream must exist before starting consumer",
            )
            raise
        except Exception as e:
            logger.error("Failed to create consumer", error=str(e))
            raise

        self._running = True
        logger.info(
            "WebSocket broadcast consumer started",
            stream=STREAM,
            consumer_name=self._consumer_name,
            subjects_count=len(EVENT_SUBJECTS),
        )

        # Message processing loop
        while self._running:
            try:
                messages = await self._subscription.fetch(batch=settings.nats_batch_size, timeout=5)

                # Check if we should still be running
                if not self._running:
                    break

                for msg in messages:
                    if not self._running:
                        break

                    await self._process_message(msg)

                # Small pause to prevent tight CPU loop
                if not messages:
                    await asyncio.sleep(0.1)
                else:
                    await asyncio.sleep(0.05)

            except asyncio.TimeoutError:
                # No messages
                if not self._running:
                    break
                await asyncio.sleep(0.1)
                continue
            except Exception as e:
                logger.error("Error fetching messages", error=str(e))
                if not self._running:
                    break
                await asyncio.sleep(1)

    async def stop(self) -> None:
        """Stop the consumer."""
        self._running = False

        if self._subscription:
            try:
                await self._subscription.unsubscribe()
            except Exception as e:
                logger.warning("Error unsubscribing", error=str(e))

        logger.info(
            "WebSocket broadcast consumer stopped",
            messages_processed=self._messages_processed,
            messages_failed=self._messages_failed,
            broadcasts_sent=self._broadcasts_sent,
        )

    async def _process_message(self, msg) -> None:
        """Process a single message and broadcast to WebSocket clients.

        Args:
            msg: NATS message
        """
        try:
            # Parse event envelope
            event_data = json.loads(msg.data.decode())
            event_type = event_data.get("event_type", "")
            subject = msg.subject

            # Only process events we care about
            if not any(subject.startswith(s.split(".")[0] + "." + s.split(".")[1]) for s in EVENT_SUBJECTS):
                # Not an event we're interested in - just ack and skip
                await msg.ack()
                return

            # Extract user_id and tenant_id from event
            user_id = event_data.get("user_id")
            tenant_id = event_data.get("tenant_id")

            if not user_id or not tenant_id:
                # No user/target - just ack and skip
                await msg.ack()
                return

            # Convert to WebSocket message format
            ws_message = self._event_to_ws_message(subject, event_data)

            # Broadcast to user's WebSocket connections
            manager = get_connection_manager(get_settings())
            recipients = await manager.broadcast_to_user(
                user_id=user_id,
                data=ws_message,
            )

            self._broadcasts_sent += recipients
            self._messages_processed += 1
            self._last_processed_at = datetime.now(timezone.utc)

            logger.debug(
                "Event broadcast to WebSocket clients",
                event_type=event_type,
                user_id=str(user_id),
                recipients=recipients,
                subject=subject,
            )

            # Acknowledge message
            await msg.ack()

        except Exception as e:
            self._messages_failed += 1
            logger.error(
                "Error processing message",
                error=str(e),
                subject=msg.subject,
            )
            # Negative acknowledgment with delay for retry
            settings = get_settings()
            await msg.nak(delay=settings.nats_nak_delay)

    def _event_to_ws_message(self, subject: str, event_data: dict[str, Any]) -> dict[str, Any]:
        """Convert NATS event to WebSocket message format.

        Args:
            subject: NATS subject
            event_data: Event payload

        Returns:
            WebSocket message dict
        """
        event_type = event_data.get("event_type", "")

        # Map event types to WebSocket message types
        message_type_map = {
            "evt.library.item_added.v1": "inventory_update",
            "evt.library.item_updated.v1": "inventory_update",
            "evt.library.item_removed.v1": "inventory_update",
            "evt.library.location_created.v1": "location_update",
            "evt.library.location_updated.v1": "location_update",
            "evt.library.location_removed.v1": "location_update",
            "evt.catalog.resolved.v1": "catalog_update",
            "evt.ingest.accepted.v1": "ingest_update",
        }

        ws_type = message_type_map.get(event_type, "event")

        return {
            "type": ws_type,
            "event_type": event_type,
            "data": event_data.get("payload", {}),
            "timestamp": event_data.get("occurred_at", datetime.now(timezone.utc).isoformat()),
            "correlation_id": event_data.get("correlation_id"),
        }

    def get_metrics(self) -> dict[str, Any]:
        """Get current consumer metrics.

        Returns:
            Metrics dictionary
        """
        return {
            "consumer_name": self._consumer_name,
            "stream": STREAM,
            "subjects_count": len(EVENT_SUBJECTS),
            "messages_processed": self._messages_processed,
            "messages_failed": self._messages_failed,
            "broadcasts_sent": self._broadcasts_sent,
            "last_processed_at": self._last_processed_at.isoformat() if self._last_processed_at else None,
            "is_running": self._running,
        }

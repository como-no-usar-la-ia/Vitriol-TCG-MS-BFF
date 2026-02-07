"""NATS integration for BFF Service.

Provides consumers that listen to backend service events
and broadcast them to connected WebSocket clients.
"""

from bff_service.nats.consumer import WebSocketBroadcastConsumer

__all__ = ["WebSocketBroadcastConsumer"]

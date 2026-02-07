"""WebSocket support for BFF Service.

Provides real-time updates for dashboard, inventory changes,
and multi-client synchronization with proactive heartbeat and metrics.
"""

from bff_service.api.websocket.manager import (
    HEARTBEAT_INTERVAL,
    HEARTBEAT_TIMEOUT,
    ConnectionManager,
    WSClient,
    get_connection_manager,
)

__all__ = [
    "ConnectionManager",
    "WSClient",
    "get_connection_manager",
    "HEARTBEAT_INTERVAL",
    "HEARTBEAT_TIMEOUT",
]

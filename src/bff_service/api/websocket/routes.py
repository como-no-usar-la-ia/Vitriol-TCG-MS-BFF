"""WebSocket routes for real-time updates.

Provides WebSocket endpoints for:
- Dashboard real-time updates
- Inventory change notifications
- Multi-client synchronization
"""

import asyncio
import json
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field
from structlog import get_logger

from bff_service.api.dependencies import CurrentUser, get_current_user
from bff_service.api.websocket.manager import ConnectionManager, WSClient, get_connection_manager
from bff_service.config import get_settings
from bff_service.security.jwt import get_jwt_service

logger = get_logger(__name__)
router = APIRouter()

# Maximum time to wait for a message from client (prevents infinite blocking)
WS_RECEIVE_TIMEOUT = 300  # 5 minutes

# Tiempo máximo para recibir el primer mensaje de autenticación
WS_AUTH_TIMEOUT = 5  # segundos


# ================================================================================
# Request/Response Schemas
# ================================================================================


class WSMessage(BaseModel):
    """WebSocket message from client."""

    type: str = Field(..., description="Message type")
    data: dict | None = Field(None, description="Message data")


class WSSubscribe(BaseModel):
    """Subscription request."""

    topic: str = Field(..., description="Topic to subscribe to")


class WSBroadcast(BaseModel):
    """Broadcast request from client (peer-to-peer)."""

    type: str = Field(..., description="Event type")
    data: dict = Field(..., description="Event data")


# ================================================================================
# WebSocket Endpoint
# ================================================================================


@router.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket) -> None:
    """Main WebSocket endpoint for real-time updates.

    Autentica via primer mensaje después de conectar:
      {"type": "auth", "token": "<JWT>"}

    Si no llega el mensaje auth en 5s, o el token es inválido,
    la conexión se cierra con código 1008.

    Message types from server:
    - `connected`: Conexión registrada en el manager
    - `welcome`: Autenticación exitosa
    - `dashboard_update`: Dashboard data changed
    - `inventory_update`: Inventory item changed
    - `location_update`: Location changed
    - `user_message`: Message from another client

    Message types from client:
    - `auth`: Primer mensaje — autenticación (__REDACTADO_AUTH__)
    - `subscribe`: Subscribe to a topic
    - `unsubscribe`: Unsubscribe from a topic
    - `broadcast`: Send message to other clients (same user)

    Args:
        websocket: WebSocket connection
    """
    manager = get_connection_manager(get_settings())
    client = None

    try:
        # Aceptar conexión primero (necesario para poder recibir mensajes)
        await websocket.accept()

        # Esperar primer mensaje de autenticación
        try:
            raw = await asyncio.wait_for(
                websocket.receive_text(),
                timeout=WS_AUTH_TIMEOUT,
            )
            auth_msg = json.loads(raw)
        except (TimeoutError, json.JSONDecodeError):
            await websocket.close(code=1008, reason="Authentication required")
            return

        if auth_msg.get("type") != "auth" or not auth_msg.get("token"):
            await websocket.close(code=1008, reason="Authentication required")
            return

        # Validar token
        jwt_service = get_jwt_service()
        try:
            payload = jwt_service.decode_token(auth_msg["token"])
            user = CurrentUser(
                user_id=payload.sub,
                tenant_id=payload.tenant_id,
                email=payload.email,
                role=payload.role,
            )
        except Exception:
            await websocket.close(code=1008, reason="Invalid token")
            return

        # Registrar conexión (accept() ya fue llamado arriba)
        client = await manager.connect(websocket, user)

        # Enviar estado inicial del usuario
        await client.send(
            {
                "type": "welcome",
                "user_id": str(user.user_id),
                "message": "Connected to BFF WebSocket",
                "server_time": datetime.now(UTC).isoformat(),
            }
        )

        # Message loop with timeout to prevent infinite blocking
        while True:
            try:
                # Receive message from client with timeout
                # This prevents the connection from hanging indefinitely
                data = await asyncio.wait_for(
                    websocket.receive_text(),
                    timeout=WS_RECEIVE_TIMEOUT
                )
                message = json.loads(data)

                await handle_message(client, message, manager)

            except TimeoutError:
                # Connection timeout - send ping and continue
                # If client doesn't respond, next receive will fail
                try:
                    await client.send({"type": "ping", "timestamp": datetime.now(UTC).isoformat()})
                except Exception:
                    # Client likely disconnected
                    break
            except WebSocketDisconnect:
                break
            except Exception as e:
                logger.error(
                    "Error handling WebSocket message",
                    client_id=client.id,
                    error=str(e),
                )
                try:
                    await client.send(
                        {
                            "type": "error",
                            "message": "Internal server error",
                        }
                    )
                except Exception:
                    # If we can't send error, connection is dead
                    break

    except WebSocketDisconnect:
        logger.info("WebSocket disconnected", client_id=client.id if client else "unknown")
    finally:
        if client:
            await manager.disconnect(client.id)


async def handle_message(
    client: WSClient, message: dict, manager: "ConnectionManager"
) -> None:
    """Handle incoming message from WebSocket client.

    Args:
        client: WebSocket client
        message: Message data
        manager: Connection manager
    """
    msg_type = message.get("type")
    msg_data = message.get("data", {})

    if msg_type == "subscribe":
        topic = msg_data.get("topic")
        if topic:
            manager.subscribe(client.id, topic)
            await client.send(
                {
                    "type": "subscribed",
                    "topic": topic,
                    "message": f"Subscribed to '{topic}'",
                }
            )

    elif msg_type == "unsubscribe":
        topic = msg_data.get("topic")
        if topic:
            manager.unsubscribe(client.id, topic)
            await client.send(
                {
                    "type": "unsubscribed",
                    "topic": topic,
                    "message": f"Unsubscribed from '{topic}'",
                }
            )

    elif msg_type == "broadcast":
        # Broadcast to other clients of the same user
        broadcast_msg = {
            "type": "user_message",
            "data": msg_data,
            "from_client_id": client.id,
            "user_id": client.user_id,
            "timestamp": datetime.now(UTC).isoformat(),
        }

        await manager.broadcast_to_user(
            client.user_id, broadcast_msg, exclude_client=client.id
        )

        # Acknowledge to sender
        await client.send(
            {
                "type": "broadcast_sent",
                "message": "Message sent to other devices",
            }
        )

    else:
        await client.send(
            {
                "type": "error",
                "message": f"Unknown message type: {msg_type}",
            }
        )


# ================================================================================
# HTTP Endpoints for WebSocket Management
# ================================================================================


@router.get("/ws/stats")
async def get_websocket_stats(
    user: CurrentUser = Depends(get_current_user),
) -> dict:
    """Get WebSocket connection statistics.

    Requires authentication. Users can only see their own connection stats.
    Admins can see all stats.

    Args:
        user: Authenticated user

    Returns:
        WebSocket statistics
    """
    manager = get_connection_manager(get_settings())
    stats = manager.get_stats()

    # Filter for regular users (show only their connections)
    if user.role != "admin":
        user_connections = manager.get_user_connections(user.user_id)
        return {
            "my_connections": len(user_connections),
            "my_connection_ids": user_connections,
        }

    return stats


@router.post("/ws/broadcast")
async def broadcast_to_user_api(
    event: WSBroadcast,
    user: CurrentUser = Depends(get_current_user),
) -> dict:
    """HTTP endpoint to broadcast a message to user's WebSocket connections.

    Allows sending real-time updates to a user's connected clients
    from HTTP endpoints (e.g., after an inventory update).

    Args:
        event: Broadcast event data
        user: Authenticated user

    Returns:
        Broadcast result
    """
    manager = get_connection_manager(get_settings())

    message = {
        "type": event.type,
        "data": event.data,
        "timestamp": datetime.now(UTC).isoformat(),
    }

    sent_count = await manager.broadcast_to_user(user.user_id, message)

    return {
        "sent": True,
        "recipients": sent_count,
        "user_id": str(user.user_id),
    }


__all__ = ["router"]

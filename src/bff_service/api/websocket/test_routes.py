"""Simple WebSocket endpoint test without authentication."""

from fastapi import APIRouter, WebSocket, Query
from datetime import UTC, datetime

router = APIRouter()

@router.websocket("/ws-test")
async def websocket_test(websocket: WebSocket) -> None:
    """Simple WebSocket test endpoint without authentication."""
    await websocket.accept()

    # Send welcome message
    await websocket.send_json({
        "type": "connected",
        "message": "WebSocket test successful",
        "timestamp": datetime.now(UTC).isoformat()
    })

    # Echo messages back
    while True:
        try:
            data = await websocket.receive_text()
            await websocket.send_json({
                "type": "echo",
                "data": data
            })
        except Exception:
            break


@router.websocket("/ws-test2")
async def websocket_test2(
    websocket: WebSocket,
    token: str | None = Query(None, description="Test token param"),
) -> None:
    """Test WebSocket with optional token parameter."""
    await websocket.accept()

    await websocket.send_json({
        "type": "connected",
        "message": f"WebSocket test2 successful (token={token})",
        "timestamp": datetime.now(UTC).isoformat()
    })

    # Echo messages back
    while True:
        try:
            data = await websocket.receive_text()
            await websocket.send_json({
                "type": "echo",
                "data": data
            })
        except Exception:
            break


@router.websocket("/ws-test3")
async def websocket_test3(
    websocket: WebSocket,
    token: str | None = Query(None, description="Test token param"),
) -> None:
    """Test WebSocket at /ws-test3 to verify routing."""
    await websocket.accept()

    await websocket.send_json({
        "type": "connected",
        "message": f"WebSocket test3 successful (token={token})",
        "timestamp": datetime.now(UTC).isoformat()
    })

    # Echo messages back
    while True:
        try:
            data = await websocket.receive_text()
            await websocket.send_json({
                "type": "echo",
                "data": data
            })
        except Exception:
            break


@router.websocket("/ws-copy")
async def websocket_copy(
    websocket: WebSocket,
    token: str | None = Query(None, description="Test token param - copy of /ws"),
) -> None:
    """Copy of the /ws endpoint in the test router to debug routing."""
    await websocket.accept()

    await websocket.send_json({
        "type": "connected",
        "message": f"WebSocket /ws-copy successful (token={token})",
        "timestamp": datetime.now(UTC).isoformat()
    })

    # Echo messages back
    while True:
        try:
            data = await websocket.receive_text()
            await websocket.send_json({
                "type": "echo",
                "data": data
            })
        except Exception:
            break

__all__ = ["router"]

"""Native FastAPI WebSocket endpoint replacing Socket.IO."""

from __future__ import annotations

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.services.realtime import ROOM_QUEUE, hub

router = APIRouter()


@router.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket, rooms: str = ROOM_QUEUE) -> None:
    room_list = [r.strip() for r in rooms.split(",") if r.strip()] or [ROOM_QUEUE]
    await hub.connect(websocket, room_list)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        hub.disconnect(websocket)
    except Exception:  # noqa: BLE001
        hub.disconnect(websocket)

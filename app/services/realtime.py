"""WebSocket hub: pushes live updates to the TV monitor, admin queue, and applicant ticket pages."""

from __future__ import annotations

import asyncio
import json
import re
from collections import defaultdict

from fastapi import WebSocket

from app.utils import display_queue_number

ROOM_QUEUE = "queue"
ROOM_MONITOR = "monitor"


def _extract_short_counter(counter_label: str, counter_number: int | None = None) -> str:
    if counter_number:
        return f"Counter {counter_number}"
    match = re.match(r"^\s*(Counter\s+\d+)", str(counter_label or ""), flags=re.IGNORECASE)
    if match:
        return match.group(1)
    return str(counter_label or "Assigned Counter")


class RealtimeHub:
    def __init__(self) -> None:
        self._rooms: dict[str, set[WebSocket]] = defaultdict(set)
        self.loop: asyncio.AbstractEventLoop | None = None

    async def connect(self, websocket: WebSocket, rooms: list[str]) -> None:
        await websocket.accept()
        for room in rooms:
            self._rooms[room].add(websocket)

    def disconnect(self, websocket: WebSocket) -> None:
        for members in self._rooms.values():
            members.discard(websocket)

    async def broadcast(self, room: str, message: dict) -> None:
        payload = json.dumps(message)
        dead: list[WebSocket] = []
        for websocket in list(self._rooms.get(room, ())):
            try:
                await websocket.send_text(payload)
            except Exception:  # noqa: BLE001
                dead.append(websocket)
        for websocket in dead:
            self.disconnect(websocket)

    def publish(self, room: str, message: dict) -> None:
        loop = self.loop
        if loop is None or loop.is_closed():
            return
        try:
            running = asyncio.get_running_loop()
        except RuntimeError:
            running = None
        coroutine = self.broadcast(room, message)
        if running is loop:
            loop.create_task(coroutine)
        else:
            asyncio.run_coroutine_threadsafe(coroutine, loop)


hub = RealtimeHub()


def notify_queue_changed() -> None:
    hub.publish(ROOM_QUEUE, {"type": "refresh"})
    hub.publish(ROOM_MONITOR, {"type": "counter_sync"})


def notify_counters_changed() -> None:
    hub.publish(ROOM_MONITOR, {"type": "counter_sync"})
    hub.publish(ROOM_QUEUE, {"type": "counter_sync"})


def notify_ticket_called(
    ticket: dict,
    counter_label: str,
    message: str | None = None,
    counter_number: int | None = None,
) -> None:
    short_counter = _extract_short_counter(
        counter_label, counter_number or ticket.get("counter_number")
    )
    hub.publish(
        ROOM_QUEUE,
        {
            "type": "ticket_called",
            "queue_number": ticket["queue_number"],
            "display_number": display_queue_number(ticket["queue_number"]),
            "counter": counter_label,
            "short_counter": short_counter,
            "message": message or f"It is your turn! Please proceed to {short_counter}.",
        },
    )


def notify_monitor_reload() -> None:
    hub.publish(ROOM_MONITOR, {"type": "reload"})

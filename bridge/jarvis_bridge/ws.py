"""WebSocket hub the UI subscribes to for live state — see shared/types.ts
BridgeEvent for the message envelope shapes this sends."""
from __future__ import annotations

import asyncio
import json

from fastapi import WebSocket

from shared import state_store


class ConnectionHub:
    def __init__(self) -> None:
        self._connections: set[WebSocket] = set()
        self._lock = asyncio.Lock()

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        async with self._lock:
            self._connections.add(ws)
        await ws.send_text(json.dumps({
            "type": "state_snapshot",
            "state": state_store.get_full_state().model_dump(),
        }))

    async def disconnect(self, ws: WebSocket) -> None:
        async with self._lock:
            self._connections.discard(ws)

    async def broadcast(self, event: dict) -> None:
        payload = json.dumps(event)
        dead = []
        async with self._lock:
            targets = list(self._connections)
        for ws in targets:
            try:
                await ws.send_text(payload)
            except Exception:
                dead.append(ws)
        if dead:
            async with self._lock:
                for ws in dead:
                    self._connections.discard(ws)


hub = ConnectionHub()


async def broadcast_mode(mode: str) -> None:
    state_store.set_mode(mode)
    await hub.broadcast({"type": "jarvis_mode", "mode": mode})


async def broadcast_assistant_delta(text_delta: str) -> None:
    await hub.broadcast({"type": "assistant_delta", "text_delta": text_delta})


async def broadcast_response_final(text: str) -> None:
    state_store.set_last_response(text)
    await hub.broadcast({"type": "response_final", "text": text})


async def broadcast_tool_event(kind: str, tool: str) -> None:
    await hub.broadcast({"type": kind, "tool": tool})


async def broadcast_full_snapshot() -> None:
    await hub.broadcast({
        "type": "state_snapshot",
        "state": state_store.get_full_state().model_dump(),
    })

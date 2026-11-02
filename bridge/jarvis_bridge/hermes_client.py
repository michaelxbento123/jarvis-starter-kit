"""Thin client for Hermes's Runs API — see docs/architecture.md for the
verified endpoint shapes. Isolated in one file on purpose: if the real SSE
field names differ slightly from what the docs described once this runs
against a live `hermes gateway`, this is the only file that needs fixing.
"""
from __future__ import annotations

import json
import os
from collections.abc import AsyncIterator

import httpx

HERMES_BASE_URL = os.environ.get("HERMES_API_BASE_URL", "http://127.0.0.1:8642")
HERMES_API_KEY = os.environ.get("HERMES_API_SERVER_KEY")


class HermesNotConfigured(RuntimeError):
    pass


def _headers() -> dict:
    if not HERMES_API_KEY:
        raise HermesNotConfigured(
            "HERMES_API_SERVER_KEY is not set. Run `hermes gateway` with "
            "API_SERVER_ENABLED=true and API_SERVER_KEY set in ~/.hermes/.env, "
            "then mirror that key into this project's .env."
        )
    return {"Authorization": f"Bearer {HERMES_API_KEY}", "Content-Type": "application/json"}


async def start_run(prompt: str, *, conversation_history: list[dict] | None = None) -> str:
    """POST /v1/runs -> run_id.

    Verified live against api_server.py's actual /v1/runs handler: it never
    reads a "conversation" (name) field at all — that's only wired up for
    the separate /v1/responses endpoint. The only continuity this endpoint
    honors is an explicit `conversation_history` array of prior messages in
    the request body, which the caller (voice_turn.py) is responsible for
    tracking and resending every time; there's no session id to reuse that
    makes the server load it for you.
    """
    async with httpx.AsyncClient(base_url=HERMES_BASE_URL, timeout=30) as client:
        resp = await client.post("/v1/runs", headers=_headers(), json={
            "input": prompt,
            **({"conversation_history": conversation_history} if conversation_history else {}),
        })
        resp.raise_for_status()
        return resp.json()["run_id"]


async def stream_run_events(run_id: str) -> AsyncIterator[dict]:
    """GET /v1/runs/{run_id}/events (SSE) -> parsed event dicts.

    Verified live against a running `hermes gateway` on 2026-07-13 (see
    docs/architecture.md's "what's still unverified" section, now resolved):
    Hermes does NOT send a separate `event:` SSE line — every event arrives
    as `data: {...}` with the event name embedded in the JSON body's
    "event" key. Confirmed event shapes:
      {"event": "message.delta", "delta": "text chunk"}
      {"event": "tool.started", "tool": "<name>", "preview": ...}
      {"event": "tool.completed", "tool": "<name>", "duration": ..., "error": bool}
      {"event": "reasoning.available", "text": "<full text so far>"}
      {"event": "run.completed", "output": "<final text>", "usage": {...}}

    Yields dicts of shape {"event": <name>, "data": <parsed json>} to keep
    the same envelope callers (voice_turn.py) already consume.
    """
    async with httpx.AsyncClient(base_url=HERMES_BASE_URL, timeout=None) as client:
        async with client.stream("GET", f"/v1/runs/{run_id}/events", headers=_headers()) as resp:
            resp.raise_for_status()
            async for line in resp.aiter_lines():
                if not line or not line.startswith("data:"):
                    continue
                raw = line.removeprefix("data:").strip()
                try:
                    data = json.loads(raw)
                except json.JSONDecodeError:
                    continue
                event_name = data.get("event") if isinstance(data, dict) else None
                yield {"event": event_name, "data": data}
                if event_name == "run.completed":
                    return


async def stop_run(run_id: str) -> None:
    async with httpx.AsyncClient(base_url=HERMES_BASE_URL, timeout=10) as client:
        await client.post(f"/v1/runs/{run_id}/stop", headers=_headers())

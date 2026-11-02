"""Connect TikTok (official API, read-only view counts) — see shared/tiktok_official.py.

GET /api/social/tiktok/connect   → sends the browser to TikTok's sign-in
GET /api/social/tiktok/callback  → the jarvis-stats website forwards TikTok's code here; we save tokens and
                                   pull the exact numbers right away.
"""
from __future__ import annotations

import asyncio
import html

from fastapi import APIRouter
from fastapi.responses import HTMLResponse, RedirectResponse

from shared import tiktok_official as tto

router = APIRouter(prefix="/api/social/tiktok")

_PAGE = ("<!doctype html><meta name=viewport content='width=device-width,initial-scale=1'>"
         "<body style='font-family:-apple-system,Arial;max-width:560px;margin:40px auto;padding:0 16px;line-height:1.5'>"
         "<h1>{t}</h1><p>{m}</p></body>")


def _page(t: str, m: str, code: int = 200) -> HTMLResponse:
    return HTMLResponse(_PAGE.format(t=html.escape(t), m=m), status_code=code)


@router.get("/connect")
def connect():
    try:
        return RedirectResponse(tto.connect_url())
    except Exception as e:
        return _page("TikTok isn't ready yet", html.escape(str(e)), 400)


@router.get("/status")
def status():
    return {"configured": tto.configured(), "connected": tto.connected()}


@router.get("/callback")
async def callback(code: str = "", state: str = "", error: str = "", error_description: str = ""):
    if error or not code:
        return _page("TikTok didn't connect", html.escape(error_description or error or "No sign-in code came back.")
                     + "<br>Close this tab and click Connect TikTok again.", 400)
    try:
        await asyncio.to_thread(tto.finish, code, state)
        vids = await asyncio.to_thread(tto.videos)
        try:
            from shared import platform_stats
            await asyncio.to_thread(platform_stats.refresh)
        except Exception:
            pass
    except Exception as e:
        return _page("TikTok didn't connect", html.escape(str(e)), 400)
    total = sum(v["views"] for v in vids)
    return _page("TikTok connected",
                 f"Jarvis can now read your exact TikTok numbers: <b>{len(vids)} videos</b>, "
                 f"<b>{total:,} views</b> total. You can close this tab.")

"""Connect YouTube Analytics (read-only, Studio's numbers) — see shared/youtube_analytics.py. Social Media Manager only.

GET /api/social/youtube/connect   → Google sign-in (open it on the Mac)
GET /api/social/youtube/callback  → saves the token and refreshes the view numbers right away
"""
from __future__ import annotations

import asyncio
import html

from fastapi import APIRouter
from fastapi.responses import HTMLResponse, RedirectResponse

from shared import youtube_analytics as ya

router = APIRouter(prefix="/api/social/youtube")

_PAGE = ("<!doctype html><meta name=viewport content='width=device-width,initial-scale=1'>"
         "<body style='font-family:-apple-system,Arial;max-width:560px;margin:40px auto;padding:0 16px;line-height:1.5'>"
         "<h1>{t}</h1><p>{m}</p></body>")


def _page(t: str, m: str, code: int = 200) -> HTMLResponse:
    return HTMLResponse(_PAGE.format(t=html.escape(t), m=m), status_code=code)


@router.get("/connect")
def connect():
    try:
        return RedirectResponse(ya.connect_url())
    except Exception as e:
        return _page("YouTube Analytics isn't ready", html.escape(str(e)), 400)


@router.get("/status")
def status():
    return {"connected": ya.connected()}


@router.get("/callback")
async def callback(code: str = "", state: str = "", error: str = ""):
    if error or not code:
        return _page("YouTube didn't connect", html.escape(error or "No sign-in code came back.")
                     + "<br>Close this tab and open the Connect link again.", 400)
    try:
        await asyncio.to_thread(ya.finish, code, state)
        n = await asyncio.to_thread(ya.numbers)
        try:
            from shared import platform_stats
            await asyncio.to_thread(platform_stats.refresh)
        except Exception:
            pass
    except Exception as e:
        msg = html.escape(str(e))
        if "not been used" in str(e) or "disabled" in str(e):
            msg += ("<br><br>Turn on the YouTube Analytics API for the Jarvis Google project (one click, then wait a "
                    "minute): <a href='https://console.cloud.google.com/apis/library/youtubeanalytics.googleapis.com?project=tranquil-vine-502319-v7'>"
                    "Enable YouTube Analytics API</a> — then open the Connect link again.")
        return _page("YouTube didn't connect", msg, 400)
    return _page("YouTube Analytics connected",
                 f"Jarvis now reads YouTube's own numbers: <b>{n['all_time']:,} views all time</b>, "
                 f"<b>{n['month']:,} this month</b> (YouTube finishes counting about a day behind; for each video Jarvis "
                 f"uses the higher of that and the live public count). You can close this tab.")

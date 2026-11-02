"""The bridge service — see docs/architecture.md.

Run with: uvicorn bridge.jarvis_bridge.app:app --port 8765 --reload
(from the repo root, with the project installed: `pip install -e .`)
"""
from __future__ import annotations

import asyncio
import logging
import os
from contextlib import asynccontextmanager

from dotenv import load_dotenv
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

load_dotenv()

# No logging config existed anywhere in this codebase before — every
# logger.info()/.warning() call (wakeword's included) was silently
# swallowed by the default WARNING-level root logger with no handler,
# which made a real production bug (the wake-word capture hang) invisible
# in logs/bridge.log even though the code was correctly logging it.
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

from shared import state_store  # noqa: E402  (must run after load_dotenv for JARVIS_DB_PATH)
from bridge.jarvis_bridge import dashboard_refresh, email_watch, scheduler, wakeword, ws  # noqa: E402
from bridge.jarvis_bridge.routes_approvals import router as approvals_router  # noqa: E402
from bridge.jarvis_bridge.routes_panels import router as panels_router  # noqa: E402
from bridge.jarvis_bridge.routes_agents import router as agents_router  # noqa: E402
from bridge.jarvis_bridge.routes_social_oauth import router as social_oauth_router  # noqa: E402
from bridge.jarvis_bridge.routes_voice import router as voice_router  # noqa: E402
from bridge.jarvis_bridge.routes_comms import router as comms_router  # noqa: E402
from bridge.jarvis_bridge.routes_tiktok import router as tiktok_router  # noqa: E402
from bridge.jarvis_bridge.routes_youtube import router as youtube_router  # noqa: E402
from bridge.jarvis_bridge.routes_docs import router as docs_router  # noqa: E402


@asynccontextmanager
async def lifespan(_app: FastAPI):
    state_store.init_db()
    # While Jarvis runs and the Mac is plugged in, don't let it go to sleep (scheduled jobs need it awake).
    # caffeinate -s only applies on AC power, so it never drains the battery; it ends when the bridge stops.
    try:
        import subprocess, sys as _sys
        if _sys.platform == "darwin":
            subprocess.Popen(["caffeinate", "-s", "-w", str(os.getpid())])
    except Exception:
        logging.getLogger(__name__).warning("couldn't start caffeinate")
    state_store.set_mode("idle")  # a restart mid-reply used to leave the screen stuck on SPEAKING
    state_store.set_last_response("")  # start each session with a clean reply box
    # Load the Kokoro voice model in the background so the first spoken
    # reply doesn't pay the ~1-2s model load. Falls back to Edge TTS on
    # its own if Kokoro isn't set up — see shared/clients/tts.py.
    from shared.clients import tts
    asyncio.create_task(asyncio.to_thread(tts.warm_up))
    scheduler_task = asyncio.create_task(scheduler.run_forever())
    # Panels otherwise only ever updated as a side effect of an active
    # voice/text turn — reported live as "the dashboard isn't updating in
    # real time" since nothing re-fetched Gmail/ads/website data while
    # Jarvis just sat idle, no matter how much time or upstream change
    # had actually happened. See dashboard_refresh.py's docstring.
    dashboard_refresh_task = asyncio.create_task(dashboard_refresh.run_forever())
    # Urgent-email alerts + hourly inbox tidy (Executive Assistant).
    email_watch_task = asyncio.create_task(email_watch.run_forever())
    # Requires the one-time macOS mic permission grant — see
    # scripts/mic_permission_test.py. Disabled via env var, not removed,
    # so it's easy to turn back on without a code change.
    from shared import kit as _kit
    if _kit.on("jarvis", "voice") and os.environ.get("JARVIS_WAKEWORD_ENABLED", "true").lower() != "false" and wakeword.saved_on():
        wakeword.start(asyncio.get_running_loop())   # the dashboard mic switch is remembered across restarts
    try:
        yield
    finally:
        scheduler_task.cancel()
        dashboard_refresh_task.cancel()
        email_watch_task.cancel()
        wakeword.stop()


app = FastAPI(title="Jarvis Bridge", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=os.environ.get("BRIDGE_CORS_ORIGINS", "http://localhost:5173").split(","),
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(panels_router)
app.include_router(agents_router)
app.include_router(approvals_router)
app.include_router(voice_router)
app.include_router(social_oauth_router)
app.include_router(comms_router)
app.include_router(tiktok_router)
app.include_router(youtube_router)
app.include_router(docs_router)


@app.get("/health")
def health():
    return {"status": "ok"}


# ---- The dashboard for the phone (through Tailscale): the built UI served by the bridge itself, so the
# phone talks to one address. Rebuilt automatically by "Start Jarvis" whenever the UI changes. ----------
_UI_DIST = os.path.join(os.path.dirname(__file__), "..", "..", "ui", "dist")


@app.get("/")
def _root():
    from fastapi.responses import RedirectResponse
    return RedirectResponse("/app/")


@app.get("/api/ui/build")
def _ui_build():
    """Which dashboard build the Mac is serving — the phone checks this and reloads itself when it changes."""
    import re as _re
    try:
        html = open(os.path.join(_UI_DIST, "index.html")).read()
        m = _re.search(r'assets/(index-[^"]+\.js)', html)
        return {"build": m.group(1) if m else ""}
    except Exception:
        return {"build": ""}


@app.middleware("http")
async def _no_stale_dashboard(request, call_next):
    """The dashboard page itself is never cached (the phone's home-screen app was holding on to an old copy);
    the hashed asset files can be cached forever because their names change with every build."""
    resp = await call_next(request)
    path = request.url.path
    if path in ("/app", "/app/", "/app/index.html") or path.endswith(".webmanifest"):
        resp.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    elif path.startswith("/app/assets/"):
        resp.headers["Cache-Control"] = "public, max-age=31536000, immutable"
    return resp


if os.path.isdir(_UI_DIST):
    from fastapi.staticfiles import StaticFiles
    app.mount("/app", StaticFiles(directory=_UI_DIST, html=True), name="app")


@app.websocket("/ws/state")
async def state_ws(websocket: WebSocket):
    await ws.hub.connect(websocket)
    try:
        while True:
            # UI doesn't need to send anything; this just keeps the socket
            # open and lets us detect disconnects via the exception below.
            await websocket.receive_text()
    except WebSocketDisconnect:
        await ws.hub.disconnect(websocket)

"""Entry point for a command-bar/voice turn — see bridge/jarvis_bridge/voice_turn.py.

/api/voice/transcribe is the other half of the wake-word flow: Electron's
main process does wake-word detection + mic capture (Porcupine needs
native mic access there), then hands the captured command audio here to
turn into text via local Whisper (shared/clients/stt.py) — everything
stays on-device, nothing is sent to a cloud STT provider.
"""
from __future__ import annotations

import os
import tempfile

from fastapi import APIRouter, UploadFile
from pydantic import BaseModel

from bridge.jarvis_bridge import voice_turn
from shared.clients import stt

router = APIRouter(prefix="/api")


class TurnRequest(BaseModel):
    prompt: str
    # Typed messages (and scheduled jobs) get a written reply only; spoken
    # requests come in through the wake word (wakeword.py) and are answered aloud.
    speak: bool = False


@router.post("/turn")
async def submit_turn(req: TurnRequest):
    final_text = await voice_turn.run_turn(req.prompt, speak=req.speak)
    return {"response": final_text}


@router.post("/voice/transcribe")
async def transcribe_voice(audio: UploadFile):
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
        path = f.name
        f.write(await audio.read())
    try:
        text = stt.transcribe(path)
    finally:
        os.unlink(path)
    return {"text": text}


@router.get("/mic")
def mic_state():
    from bridge.jarvis_bridge import wakeword
    available = os.environ.get("JARVIS_WAKEWORD_ENABLED", "true").lower() != "false"
    return {"on": wakeword.is_on(), "available": available}


@router.post("/mic")
async def mic_toggle(body: dict):
    """Dashboard mic switch: on = listening for "Hey Jarvis", off = microphone fully closed."""
    import asyncio
    from bridge.jarvis_bridge import wakeword
    if os.environ.get("JARVIS_WAKEWORD_ENABLED", "true").lower() == "false":
        return {"on": False, "available": False}
    loop = asyncio.get_running_loop()
    on = await asyncio.to_thread(wakeword.set_on, bool(body.get("on")), loop)
    return {"on": on, "available": True}


# ---- Talking to Jarvis from the phone ------------------------------------------------------------
# The phone records a clip (Safari: audio/mp4), sends it here; it's transcribed on this Mac (local Whisper),
# answered like a typed message, and the reply comes back as text plus a spoken audio file the phone plays.
# Nothing is played out loud on the Mac.

_PHONE_AUDIO = os.path.join(os.path.dirname(__file__), "..", "..", "data", "phone_audio")


@router.post("/voice/phone")
async def phone_voice(audio: UploadFile):
    import asyncio
    import glob
    import shutil
    import time
    import uuid
    from shared.clients import tts
    ct = (audio.content_type or "").lower()
    ext = ".mp4" if "mp4" in ct or "m4a" in ct or "aac" in ct else ".webm" if "webm" in ct else ".ogg" if "ogg" in ct else ".wav"
    with tempfile.NamedTemporaryFile(suffix=ext, delete=False) as f:
        path = f.name
        f.write(await audio.read())
    try:
        text = (await asyncio.to_thread(stt.transcribe, path)).strip()
    except Exception as e:
        return {"error": f"Couldn't understand the recording ({type(e).__name__})."}
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass
    if not text:
        return {"error": "I didn't catch anything — hold the phone closer and try again."}
    reply = await voice_turn.run_turn(text, speak=False)
    out = {"transcript": text, "response": reply}
    try:
        os.makedirs(_PHONE_AUDIO, exist_ok=True)
        for old in glob.glob(os.path.join(_PHONE_AUDIO, "*")):
            if time.time() - os.path.getmtime(old) > 3600:
                os.unlink(old)
        spoken = (reply or "")[:900]
        if spoken:
            src = await tts.synthesize(spoken)
            aid = uuid.uuid4().hex[:12] + os.path.splitext(src)[1]
            shutil.move(src, os.path.join(_PHONE_AUDIO, aid))
            out["audio"] = f"/api/voice/phone-audio/{aid}"
    except Exception:
        pass
    return out


@router.get("/voice/phone-audio/{name}")
def phone_audio(name: str):
    import re
    from fastapi.responses import FileResponse, JSONResponse
    if not re.fullmatch(r"[0-9a-f]{12}\.(wav|mp3)", name):
        return JSONResponse({"error": "not found"}, status_code=404)
    p = os.path.join(_PHONE_AUDIO, name)
    if not os.path.exists(p):
        return JSONResponse({"error": "not found"}, status_code=404)
    return FileResponse(p, media_type="audio/wav" if name.endswith(".wav") else "audio/mpeg")

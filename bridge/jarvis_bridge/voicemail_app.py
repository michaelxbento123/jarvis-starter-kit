"""PUBLIC voicemail line for Twilio (runs on 127.0.0.1:8766; Tailscale Funnel publishes only /twilio on :8443).

Nothing else of Jarvis is reachable through here. Every request must carry a valid Twilio signature (made with
__OWNER__'s Twilio Auth Token), so nobody else can use it. Jarvis greets the caller as __OWNER__'s personal AI
assistant and collects: name, callback number, business (if any), and the message.
"""
from __future__ import annotations

import json
import re
import threading
import urllib.request
from xml.sax.saxutils import escape

from fastapi import FastAPI, Request
from fastapi.responses import PlainTextResponse, Response

from shared import voicemail as vm

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


def _say(text: str) -> str:
    return f'<Say voice="{vm.VOICE}">{escape(text)}</Say>'


def _gather(step: str, prompt: str, pause: str = "auto", timeout: int = 6) -> Response:
    url = escape(f"{vm.cfg().get('public_base', '')}/twilio/step?s={step}")
    xml = (f'<?xml version="1.0" encoding="UTF-8"?><Response>'
           f'<Gather input="speech" action="{url}" method="POST" speechTimeout="{pause}" timeout="{timeout}" '
           f'language="en-US" actionOnEmptyResult="true">{_say(prompt)}</Gather></Response>')
    return Response(xml, media_type="application/xml")


def _end(text: str) -> Response:
    return Response(f'<?xml version="1.0" encoding="UTF-8"?><Response>{_say(text)}<Hangup/></Response>', media_type="application/xml")


async def _checked(req: Request) -> dict | None:
    form = dict((await req.form()).items())
    path = req.url.path + (("?" + req.url.query) if req.url.query else "")
    if not vm.valid_signature(path, form, req.headers.get("X-Twilio-Signature", "")):
        return None
    return form


def _finish(sid: str, call: dict) -> None:
    if call.get("saved"):
        return
    call["saved"] = True
    vm.call_put(sid, call)
    rec = vm.save_message({**call, "sid": sid})

    def notify():
        try:
            req = urllib.request.Request("http://127.0.0.1:8765/api/voicemail/new", data=json.dumps(rec).encode(),
                                         headers={"Content-Type": "application/json"}, method="POST")
            urllib.request.urlopen(req, timeout=20).read()
        except Exception:
            pass
    threading.Thread(target=notify, daemon=True).start()


def _first_name(name: str) -> str:
    return (name or "").split(" ")[0].strip(".,") or ""


@app.post("/twilio/voice")
async def voice(req: Request):
    form = await _checked(req)
    if form is None:
        return PlainTextResponse("forbidden", status_code=403)
    sid = form.get("CallSid", "")
    vm.call_put(sid, {"caller_id": form.get("From", ""), "tries": {}})
    return _gather("name", "Hello, you've reached __OWNER__'s personal A.I. assistant, Jarvis. __OWNER__ can't take your call "
                           "right now, but I'll make sure he gets your message. May I have your name, please?")


@app.post("/twilio/step")
async def step(req: Request, s: str = ""):
    form = await _checked(req)
    if form is None:
        return PlainTextResponse("forbidden", status_code=403)
    sid = form.get("CallSid", "")
    call = vm.call_get(sid) or {"caller_id": form.get("From", ""), "tries": {}}
    said = (form.get("SpeechResult") or "").strip()
    tries = call.setdefault("tries", {})
    caller = re.sub(r"\D", "", call.get("caller_id", ""))[-10:]

    if not said and tries.get(s, 0) < 1 and s in ("name", "number", "message"):
        tries[s] = tries.get(s, 0) + 1
        vm.call_put(sid, call)
        again = {"name": "Sorry, I didn't catch that. What's your name?",
                 "number": "Sorry, I didn't catch that. What's the best number to reach you?",
                 "message": "I'm still here. Go ahead and leave your message for __OWNER__."}[s]
        return _gather(s, again, "3" if s == "message" else "auto", 8)

    if s == "name":
        call["name"] = re.sub(r"^(hi|hello|hey)?[, ]*(my name is|this is|it's|it is|i'm|i am)\s+", "", said, flags=re.I).strip(" .") or ""
        vm.call_put(sid, call)
        hi = f"Thanks, {_first_name(call['name'])}." if call["name"] else "Thanks."
        if len(caller) == 10:
            return _gather("number", f"{hi} Is the number you're calling from, ending in {' '.join(caller[-4:])}, the best "
                                     "number to reach you? Say yes, or tell me a different number.")
        return _gather("number", f"{hi} What's the best phone number to reach you?")

    if s == "number":
        digits = vm.number_from_speech(said)
        if digits:
            call["number"] = digits
        elif caller and (re.search(r"\b(yes|yeah|yep|correct|right|sure|that's fine|that one|ok|okay)\b", said, re.I) or not said):
            call["number"] = caller
        else:
            call["number"] = caller or ""
        vm.call_put(sid, call)
        return _gather("business", "Got it. Are you calling from a business? If so, which one? Otherwise, just say no.")

    if s == "business":
        biz = re.sub(r"^(yes|yeah|yep)?[, ]*(i'm|i am|we're|we are)?\s*(calling|call)?\s*(from|with)\s+", "", said, flags=re.I).strip(" .")
        call["business"] = "" if re.fullmatch(r"(no|nope|nah|no business|personal|it's personal|not really|none|no it's personal)[ .!]*", said.strip().lower()) or not said else biz
        vm.call_put(sid, call)
        return _gather("message", "Thank you. Go ahead and leave your message for __OWNER__. I'm listening.", "3", 8)

    if s == "message":
        call["message"] = said
        _finish(sid, call)
        name = _first_name(call.get("name", ""))
        return _end(f"Thank you{', ' + name if name else ''}. I'll pass your message along to __OWNER__ right away. Goodbye.")

    return _end("Thank you for calling. Goodbye.")


@app.post("/twilio/status")
async def status(req: Request):
    """Call ended (Twilio's status callback): save whatever we got if the caller hung up early."""
    form = await _checked(req)
    if form is None:
        return PlainTextResponse("forbidden", status_code=403)
    sid = form.get("CallSid", "")
    call = vm.call_get(sid)
    if call and not call.get("saved") and (call.get("name") or call.get("message") or call.get("number")):
        if not call.get("message"):
            call["message"] = "(hung up before leaving a message)"
        _finish(sid, call)
    return PlainTextResponse("ok")

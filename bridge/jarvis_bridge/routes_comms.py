"""Texting Jarvis (iMessage) and Jarvis answering missed calls (voicemail) — private endpoints for the dashboard,
plus starting the separate public voicemail line."""
from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import signal
import subprocess
import sys
import time
from pathlib import Path

from fastapi import APIRouter

ROOT = Path(__file__).resolve().parent.parent.parent
PIDFILE = ROOT / "data" / "voicemail_server.pid"
logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api")


# ---------------- public voicemail line (child process + Tailscale Funnel) ----------------

def _ts() -> str | None:
    from bridge.jarvis_bridge.routes_agents import _tailscale_bin
    t = _tailscale_bin()
    return None if not t or t.startswith("/Applications/") else t


def _kill_old() -> None:
    try:
        pid = int(PIDFILE.read_text().strip())
        os.kill(pid, signal.SIGTERM)
        time.sleep(1)
    except Exception:
        pass


def start_public_line() -> dict:
    """(Re)start the voicemail server on 127.0.0.1:8766 and publish ONLY /twilio on :8443 via Tailscale Funnel."""
    from shared import voicemail as vm
    if not vm.configured():
        return {"started": False, "why": "Twilio isn't set up yet"}
    _kill_old()
    log = open(ROOT / "logs" / "voicemail.log", "a")
    p = subprocess.Popen([sys.executable, "-m", "uvicorn", "bridge.jarvis_bridge.voicemail_app:app", "--host", "127.0.0.1",
                          "--port", str(vm.PORT), "--log-level", "warning"], cwd=ROOT, stdout=log, stderr=log, start_new_session=True)
    PIDFILE.write_text(str(p.pid))
    ts = _ts()
    if not ts:
        return {"started": True, "public": False, "why": "Tailscale's command-line tool isn't available"}
    try:
        st = json.loads(subprocess.run([ts, "status", "--json"], capture_output=True, text=True, timeout=15).stdout or "{}")
        dns = ((st.get("Self") or {}).get("DNSName") or "").rstrip(".")
        if dns:
            vm.set_public_base(f"https://{dns}:{vm.FUNNEL_PORT}")
    except Exception:
        pass
    out = ""
    try:
        r = subprocess.run([ts, "funnel", "--bg", "--yes", f"--https={vm.FUNNEL_PORT}", "--set-path=/twilio",
                            f"http://127.0.0.1:{vm.PORT}/twilio"], capture_output=True, text=True, timeout=25)
        out = (r.stdout or "") + (r.stderr or "")
    except subprocess.TimeoutExpired as e:
        out = ((e.stdout or b"").decode() if isinstance(e.stdout, bytes) else (e.stdout or "")) + \
              ((e.stderr or b"").decode() if isinstance(e.stderr, bytes) else (e.stderr or ""))
    with open(ROOT / "logs" / "tailscale.log", "a") as f:
        f.write(f"\n[{time.strftime('%Y-%m-%d %H:%M')}] funnel: {out[-800:]}\n")
    link = re.search(r"https://login\.tailscale\.com/\S+", out)
    return {"started": True, "public": not link, "enable_link": link.group(0) if link else None}


def _funnel_on() -> bool:
    ts = _ts()
    if not ts:
        return False
    try:
        s = subprocess.run([ts, "funnel", "status"], capture_output=True, text=True, timeout=15).stdout
    except Exception:
        return False
    return "8443" in s and "Funnel on" in s and "/twilio" in s


# ---------------- iMessage ----------------

@router.get("/comms/status")
async def comms_status():
    from shared import imessage, voicemail as vm

    def build():
        im = imessage.status()
        acct = imessage.messages_account() if sys.platform == "darwin" else {"ok": False, "error": "not a Mac"}
        last = {}
        try:
            last = json.loads((ROOT / "logs" / "funnel_last.json").read_text())
        except Exception:
            pass
        return {"imessage": {**im, "messages_account": acct},
                "voicemail": {"configured": vm.configured(), "number": vm.cfg().get("number"),
                              "webhook": vm.webhook_url(), "status_webhook": (vm.webhook_url() or "").replace("/voice", "/status") or None,
                              "public_on": _funnel_on(), "enable_link": last.get("enable_link"),
                              "messages": vm.messages(15)}}
    return await asyncio.to_thread(build)


@router.post("/comms/imessage/owner")
async def imessage_owner(body: dict):
    from shared import imessage
    try:
        emails = [e.strip() for e in re.split(r"[,\s]+", body.get("emails") or "") if "@" in e]
        return {"ok": True, **imessage.set_owner(body.get("phone") or "", emails)}
    except ValueError as e:
        return {"ok": False, "message": str(e)}


@router.post("/comms/imessage/test")
async def imessage_test():
    from shared import imessage
    r = await asyncio.to_thread(imessage.text_owner, "Hi __OWNER__ — this is Jarvis. Texting works! Text me here any time, "
                                                       "just like talking to me on the computer.")
    return {"ok": r.get("sent"), "message": "Sent — check your iPhone." if r.get("sent") else f"Couldn't send: {r.get('error')}"}


# ---------------- voicemail ----------------

@router.post("/comms/voicemail/setup")
async def voicemail_setup(body: dict):
    from shared import voicemail as vm
    try:
        vm.save_cfg(body.get("sid", ""), body.get("token", ""), body.get("number", ""))
    except ValueError as e:
        return {"ok": False, "message": str(e)}
    r = await asyncio.to_thread(start_public_line)
    try:
        (ROOT / "logs" / "funnel_last.json").write_text(json.dumps(r))
    except Exception:
        pass
    msg = ("Saved. Tailscale needs a one-time OK to open the public voicemail line — open the link shown below."
           if r.get("enable_link") else "Saved and the voicemail line is on. Now paste the two links below into Twilio.")
    return {"ok": True, "message": msg, **r}


@router.post("/comms/voicemail/restart-line")
async def voicemail_restart():
    r = await asyncio.to_thread(start_public_line)
    try:
        (ROOT / "logs" / "funnel_last.json").write_text(json.dumps(r))
    except Exception:
        pass
    return r


@router.post("/voicemail/new")
async def voicemail_new(rec: dict):
    """Called by the local voicemail server after a call: text __OWNER__ and update the dashboard."""
    from shared import imessage, voicemail as vm
    from bridge.jarvis_bridge import ws
    text = vm.summary_text(rec)
    await asyncio.to_thread(imessage.text_owner, text)
    try:
        await ws.hub.broadcast({"type": "state_patch", "patch": {"voicemail_new": {"nonce": time.time(), "text": text}}})
    except Exception:
        pass
    return {"ok": True}


@router.post("/comms/voicemail/heard")
async def voicemail_heard(body: dict | None = None):
    from shared import voicemail as vm
    return {"marked": vm.mark_heard((body or {}).get("id"))}

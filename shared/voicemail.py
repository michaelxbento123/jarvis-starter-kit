"""Jarvis answers __OWNER__'s missed calls (Twilio).

__OWNER__'s carrier forwards calls he doesn't answer to his Twilio number. Twilio asks Jarvis's small public
voicemail server (port 8766, published by Tailscale Funnel on :8443 under /twilio only — the rest of Jarvis
stays private) what to say. Jarvis greets the caller as __OWNER__'s personal AI assistant, collects their name,
callback number, business (if any) and message, then texts __OWNER__ a summary and lists it on the dashboard.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import time
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

ROOT = Path(__file__).resolve().parent.parent
CFG = ROOT / "data" / "voicemail.json"
STORE = ROOT / "data" / "voicemail" / "messages.jsonl"
CALLS = ROOT / "data" / "voicemail" / "calls"
PORT = 8766
FUNNEL_PORT = 8443
VOICE = "Polly.Brian-Neural"      # British male neural voice, close to Jarvis's own


def cfg() -> dict:
    try:
        return json.loads(CFG.read_text())
    except Exception:
        return {}


def save_cfg(sid: str, token: str, number: str) -> dict:
    sid, token = (sid or "").strip(), (token or "").strip()
    if not re.fullmatch(r"AC[0-9a-fA-F]{32}", sid):
        raise ValueError("The Account SID starts with AC and is 34 characters — copy it from the Twilio Console home page.")
    if not re.fullmatch(r"[0-9a-fA-F]{32}", token):
        raise ValueError("The Auth Token is 32 letters/numbers — click 'Show' next to Auth Token in the Twilio Console and copy it.")
    digits = re.sub(r"\D", "", number or "")
    if len(digits) not in (10, 11):
        raise ValueError("Enter your Twilio phone number (10 digits).")
    c = cfg()
    c.update(account_sid=sid, auth_token=token, number="+1" + digits[-10:])
    CFG.parent.mkdir(exist_ok=True)
    CFG.write_text(json.dumps(c, indent=1))
    try:
        CFG.chmod(0o600)
    except Exception:
        pass
    return c


def configured() -> bool:
    c = cfg()
    return bool(c.get("account_sid") and c.get("auth_token"))


def set_public_base(url: str) -> None:
    c = cfg()
    c["public_base"] = url.rstrip("/")
    CFG.parent.mkdir(exist_ok=True)
    CFG.write_text(json.dumps(c, indent=1))


def webhook_url() -> str | None:
    b = cfg().get("public_base")
    return f"{b}/twilio/voice" if b else None


# ---- Twilio request signature (so only Twilio can use the public line) ----------------------------

def _sig(url: str, params: dict, token: str) -> str:
    s = url + "".join(k + str(params[k]) for k in sorted(params))
    return base64.b64encode(hmac.new(token.encode(), s.encode(), hashlib.sha1).digest()).decode()


def valid_signature(path_and_query: str, params: dict, header: str) -> bool:
    token, base = cfg().get("auth_token"), cfg().get("public_base")
    if not token or not base or not header:
        return False
    url = base + path_and_query
    parts = urlsplit(url)
    host = parts.hostname or ""
    variants = {url, urlunsplit(parts._replace(netloc=host))}      # Twilio signs voice webhooks with/without the port
    if parts.port is None:
        variants.add(urlunsplit(parts._replace(netloc=f"{host}:443")))
    return any(hmac.compare_digest(_sig(v, params, token), header) for v in variants)


# ---- per-call notes and finished messages ---------------------------------------------------------

def call_get(sid: str) -> dict:
    try:
        return json.loads((CALLS / f"{re.sub(r'[^A-Za-z0-9]', '', sid)}.json").read_text())
    except Exception:
        return {}


def call_put(sid: str, d: dict) -> None:
    CALLS.mkdir(parents=True, exist_ok=True)
    (CALLS / f"{re.sub(r'[^A-Za-z0-9]', '', sid)}.json").write_text(json.dumps(d, indent=1))


def save_message(d: dict) -> dict:
    STORE.parent.mkdir(parents=True, exist_ok=True)
    rec = {"id": d.get("sid", "")[-10:] or str(int(time.time())), "at": time.strftime("%Y-%m-%d %H:%M"),
           "name": d.get("name", ""), "number": pretty_number(d.get("number", "")), "business": d.get("business", ""),
           "message": d.get("message", ""), "caller_id": d.get("caller_id", ""), "heard": False}
    with STORE.open("a") as f:
        f.write(json.dumps(rec) + "\n")
    return rec


def messages(limit: int = 30) -> list[dict]:
    try:
        rows = [json.loads(l) for l in STORE.read_text().splitlines() if l.strip()]
    except Exception:
        rows = []
    return list(reversed(rows))[:limit]


def mark_heard(mid: str | None = None) -> int:
    rows = list(reversed(messages(10_000)))
    n = 0
    for r in rows:
        if not r.get("heard") and (mid is None or r["id"] == mid):
            r["heard"] = True
            n += 1
    STORE.parent.mkdir(parents=True, exist_ok=True)
    STORE.write_text("".join(json.dumps(r) + "\n" for r in rows))
    return n


def summary_text(rec: dict) -> str:
    who = rec.get("name") or "Someone"
    biz = f" from {rec['business']}" if rec.get("business") else ""
    num = rec.get("number") or rec.get("caller_id") or "no number given"
    msg = rec.get("message") or "(no message left)"
    return f"Missed call — {who}{biz}\nCall back: {num}\nMessage: {msg}"


def spoken_number(n: str) -> str:
    d = re.sub(r"\D", "", n or "")[-10:]
    return " ".join(d) if d else ""


def number_from_speech(s: str) -> str:
    words = {"zero": "0", "oh": "0", "o": "0", "one": "1", "two": "2", "to": "2", "too": "2", "three": "3", "four": "4",
             "for": "4", "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9"}
    toks = re.findall(r"[a-z]+|\d", (s or "").lower())
    d = "".join(words.get(t, t if t.isdigit() else "") for t in toks)
    return d if len(d) >= 7 else ""


def pretty_number(n: str) -> str:
    d = re.sub(r"\D", "", n or "")
    d = d[-10:] if len(d) >= 10 else d
    return f"({d[:3]}) {d[3:6]}-{d[6:]}" if len(d) == 10 else (n or "")

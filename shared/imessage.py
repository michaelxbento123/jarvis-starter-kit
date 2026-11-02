"""Text Jarvis from your iPhone (iMessage).

How it works: the Messages app on this Mac is signed in with Jarvis's OWN Apple ID. __OWNER__ texts that Apple ID
from his iPhone; Jarvis reads new messages from the Messages database on this Mac, answers them exactly like a
typed request, and replies in the same conversation through the Messages app.

Safety: ONLY messages from __OWNER__'s own number / email (saved in data/imessage.json) are answered. Texts from
anyone else are never treated as instructions and are ignored.

Needs (one time): Full Disk Access for the app running Jarvis (Terminal), and OK-ing "control Messages".
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CFG = ROOT / "data" / "imessage.json"
LOG = ROOT / "logs" / "imessage.jsonl"
CHAT_DB = Path.home() / "Library" / "Messages" / "chat.db"
APPLE_EPOCH = 978307200


def _cfg() -> dict:
    try:
        return json.loads(CFG.read_text())
    except Exception:
        return {}


def _save_cfg(c: dict) -> None:
    CFG.parent.mkdir(exist_ok=True)
    CFG.write_text(json.dumps(c, indent=1))


def norm(handle: str) -> str:
    """Phone numbers → last 10 digits; emails → lowercase. Lets '+1 (352) 555-1234' match '3525551234'."""
    h = (handle or "").strip().lower()
    if "@" in h:
        return h
    d = re.sub(r"\D", "", h)
    return d[-10:] if len(d) >= 10 else d


def allowed() -> list[str]:
    return [norm(x) for x in _cfg().get("allowed", []) if norm(x)]


def set_owner(phone: str, emails: list[str] | None = None) -> dict:
    vals = [x for x in [phone, *(emails or [])] if x and norm(x)]
    if not vals or (norm(phone) and len(norm(phone)) != 10 and "@" not in phone):
        raise ValueError("Enter your 10-digit iPhone number (e.g. 352-555-1234).")
    c = _cfg()
    c["allowed"] = vals
    c["reply_to"] = ("+1" + norm(phone)) if len(norm(phone)) == 10 else phone.strip()
    _save_cfg(c)
    return status()


def _db() -> sqlite3.Connection:
    return sqlite3.connect(f"file:{CHAT_DB}?mode=ro", uri=True, timeout=5)


def can_read() -> tuple[bool, str]:
    if not CHAT_DB.exists():
        return False, "no_messages_db"
    try:
        with _db() as c:
            c.execute("SELECT MAX(ROWID) FROM message").fetchone()
        return True, ""
    except Exception as e:
        return False, "no_full_disk_access" if "authorization" in str(e).lower() or "unable to open" in str(e).lower() or "operation not permitted" in str(e).lower() else str(e)[:160]


def _text(text, body) -> str:
    """Newer macOS keeps the message text in attributedBody (a serialized NSAttributedString)."""
    if text:
        return text
    if not body:
        return ""
    b = bytes(body)
    i = b.find(b"NSString")
    if i < 0:
        return ""
    j = b.find(b"+", i)
    if j < 0 or j + 1 >= len(b):
        return ""
    n, k = b[j + 1], j + 2
    if n == 0x81:
        n, k = int.from_bytes(b[k:k + 2], "little"), k + 2
    elif n == 0x82:
        n, k = int.from_bytes(b[k:k + 3], "little"), k + 3
    return b[k:k + n].decode("utf-8", "ignore")


def latest_rowid() -> int:
    with _db() as c:
        return c.execute("SELECT IFNULL(MAX(ROWID),0) FROM message").fetchone()[0]


def new_messages(after: int) -> list[dict]:
    """Incoming texts after ROWID `after` (from anyone — the caller filters by allowed())."""
    q = ("SELECT m.ROWID, m.text, m.attributedBody, h.id, m.date, m.cache_has_attachments FROM message m "
         "LEFT JOIN handle h ON m.handle_id = h.ROWID WHERE m.ROWID > ? AND m.is_from_me = 0 ORDER BY m.ROWID LIMIT 50")
    with _db() as c:
        rows = c.execute(q, (after,)).fetchall()
    out = []
    for rid, text, body, handle, date, att in rows:
        secs = (date / 1e9 if date and date > 1e12 else (date or 0)) + APPLE_EPOCH
        out.append({"rowid": rid, "text": _text(text, body).replace("￼", "").strip(), "from": handle or "",
                    "at": secs, "attachment": bool(att)})
    return out


def _osa_quote(s: str) -> str:
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def send(to: str, text: str) -> dict:
    """Send an iMessage from Jarvis's Apple ID (the Messages app on this Mac)."""
    text = (text or "").strip()
    if not text:
        return {"sent": False, "error": "empty"}
    script = (f'tell application "Messages"\n'
              f'  set svc to 1st account whose service type = iMessage\n'
              f'  send {_osa_quote(text[:4000])} to participant {_osa_quote(to)} of svc\n'
              f'end tell')
    r = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=30)
    ok = r.returncode == 0
    _log({"dir": "out", "to": to, "text": text[:500], "ok": ok, "error": r.stderr.strip()[:200] if not ok else ""})
    return {"sent": ok, "error": "" if ok else (r.stderr.strip()[:300] or "Messages didn't send it")}


def text_owner(text: str) -> dict:
    """Jarvis texts __OWNER__ (voicemail alerts etc.). No-op until iMessage is set up."""
    to = _cfg().get("reply_to")
    if not to:
        return {"sent": False, "error": "iMessage isn't set up yet"}
    return send(to, text)


def _log(d: dict) -> None:
    try:
        LOG.parent.mkdir(exist_ok=True)
        with LOG.open("a") as f:
            f.write(json.dumps({"ts": time.strftime("%Y-%m-%d %H:%M:%S"), **d}) + "\n")
    except Exception:
        pass


def messages_account() -> dict:
    """Which iMessage account the Messages app is signed in with (needs the 'control Messages' OK)."""
    r = subprocess.run(["osascript", "-e", 'tell application "Messages" to get description of (1st account whose service type = iMessage)'],
                       capture_output=True, text=True, timeout=20)
    if r.returncode != 0:
        err = r.stderr.strip()
        return {"ok": False, "error": "needs_automation_ok" if "-1743" in err or "not allowed" in err.lower() else err[:200]}
    return {"ok": True, "account": r.stdout.strip()}


def status() -> dict:
    ok, why = can_read()
    c = _cfg()
    import sys
    return {"messages_db": CHAT_DB.exists(), "full_disk_access": ok, "problem": why,
            "owner_saved": bool(c.get("allowed")), "reply_to": c.get("reply_to"),
            "app_needing_access": "Terminal" if os.environ.get("TERM_PROGRAM") or os.environ.get("TERM") else os.path.realpath(sys.executable),
            "python_path": os.path.realpath(sys.executable),
            "ready": ok and bool(c.get("allowed"))}

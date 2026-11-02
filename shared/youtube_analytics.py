"""YouTube Analytics — the same view numbers YouTube Studio uses (Oct 24, 2026). Social Media Manager only.

Why: the card read YouTube's PUBLIC view counts (Data API), which update more slowly than Studio and leave out
views on videos that were later deleted (Oct 24: card 100, Studio 104). __OWNER__ connects once: on the Mac he opens
127.0.0.1:8765/api/social/youtube/connect and signs in to the Google account that owns the social page channel.
Read-only scopes (yt-analytics.readonly + youtube.readonly) — this can't upload, edit or delete anything.
Uses the same Google app as Gmail (GMAIL_CREDENTIALS_PATH); the token lives only on this Mac in
data/youtube_analytics_token.json and refreshes itself.
Note: YouTube's Analytics numbers finish processing about a day behind; Studio adds the last hours on top.
So each video uses the HIGHER of its Analytics views and its public count — never a guess, never added twice.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import secrets
import time
import urllib.parse
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
TOKEN = ROOT / "data" / "youtube_analytics_token.json"
PENDING = ROOT / "data" / "youtube_analytics_pending.json"
SCOPES = "https://www.googleapis.com/auth/yt-analytics.readonly https://www.googleapis.com/auth/youtube.readonly"
REDIRECT = "http://127.0.0.1:8765/api/social/youtube/callback"   # loopback address: allowed for the desktop Google app
AUTH = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
REPORTS = "https://youtubeanalytics.googleapis.com/v2/reports"


def _client() -> dict:
    from dotenv import dotenv_values
    path = (dotenv_values(__import__("shared.kit", fromlist=["x"]).hermes_home() / ".env").get("GMAIL_CREDENTIALS_PATH") or
            os.environ.get("GMAIL_CREDENTIALS_PATH") or "")
    d = json.loads(Path(path).read_text())
    return d.get("installed") or d.get("web") or {}


def _save(p: Path, d: dict) -> None:
    p.parent.mkdir(exist_ok=True)
    p.write_text(json.dumps(d, indent=1))
    try:
        os.chmod(p, 0o600)
    except Exception:
        pass


def connected() -> bool:
    try:
        return bool(json.loads(TOKEN.read_text()).get("refresh_token"))
    except Exception:
        return False


def connect_url() -> str:
    c = _client()
    verifier = secrets.token_urlsafe(64)
    state = secrets.token_urlsafe(16)
    _save(PENDING, {"state": state, "verifier": verifier, "at": time.time()})
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    q = {"client_id": c["client_id"], "redirect_uri": REDIRECT, "response_type": "code", "scope": SCOPES,
         "access_type": "offline", "prompt": "consent", "state": state, "code_challenge": challenge,
         "code_challenge_method": "S256"}
    return AUTH + "?" + urllib.parse.urlencode(q)


def finish(code: str, state: str) -> None:
    p = json.loads(PENDING.read_text())
    if state != p.get("state"):
        raise RuntimeError("That sign-in link expired — click Connect YouTube Analytics again.")
    c = _client()
    r = httpx.post(TOKEN_URL, data={"code": code, "client_id": c["client_id"], "client_secret": c.get("client_secret", ""),
                                    "redirect_uri": REDIRECT, "grant_type": "authorization_code",
                                    "code_verifier": p["verifier"]}, timeout=30)
    d = r.json()
    if "refresh_token" not in d:
        raise RuntimeError(d.get("error_description") or d.get("error") or "Google didn't return a sign-in token.")
    d["expires_at"] = time.time() + int(d.get("expires_in", 3600)) - 60
    _save(TOKEN, d)
    try:
        PENDING.unlink()
    except Exception:
        pass


def _access() -> str:
    d = json.loads(TOKEN.read_text())
    if time.time() < d.get("expires_at", 0) and d.get("access_token"):
        return d["access_token"]
    c = _client()
    r = httpx.post(TOKEN_URL, data={"client_id": c["client_id"], "client_secret": c.get("client_secret", ""),
                                    "refresh_token": d["refresh_token"], "grant_type": "refresh_token"}, timeout=30).json()
    if "access_token" not in r:
        raise RuntimeError(r.get("error_description") or r.get("error") or "YouTube sign-in needs renewing")
    d.update(access_token=r["access_token"], expires_at=time.time() + int(r.get("expires_in", 3600)) - 60)
    _save(TOKEN, d)
    return d["access_token"]


def _report(**q) -> dict:
    q = {"ids": "channel==MINE", "metrics": "views", "endDate": time.strftime("%Y-%m-%d"), **q}
    r = httpx.get(REPORTS, params=q, headers={"Authorization": f"Bearer {_access()}"}, timeout=40)
    d = r.json()
    if r.status_code != 200:
        raise RuntimeError((d.get("error") or {}).get("message") or f"YouTube Analytics error {r.status_code}")
    return d


def numbers() -> dict:
    """{per_video: {video_id: views}, all_time: int, month: int, updated} — straight from YouTube Analytics."""
    start = "2005-04-23"
    per = {}
    d = _report(startDate=start, dimensions="video", sort="-views", maxResults=200)
    for row in d.get("rows") or []:
        per[str(row[0])] = int(row[1] or 0)
    tot = _report(startDate=start).get("rows") or [[0]]
    mon = _report(startDate=time.strftime("%Y-%m-01")).get("rows") or [[0]]
    return {"per_video": per, "all_time": int(tot[0][0] or 0), "month": int(mon[0][0] or 0),
            "month_name": time.strftime("%Y-%m"), "updated": time.strftime("%Y-%m-%d %H:%M")}

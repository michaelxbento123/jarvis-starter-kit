"""Exact TikTok numbers from TikTok's official API (Oct 22).

__OWNER__'s own TikTok developer app "JARVIS Stats" (the owner's own TikTok developer app), scopes
user.info.basic + user.info.stats + video.list. He connects once (Connect TikTok link → TikTok sign-in →
the jarvis-stats website passes the code back to the bridge on this Mac). Tokens live only on this Mac in
data/tiktok_official.json; the access token (24h) is refreshed automatically with the refresh token (1 year).
Read-only: this never posts anything.
"""
from __future__ import annotations

import json
import os
import secrets
import time
import urllib.parse
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
TOKENS = ROOT / "data" / "tiktok_official.json"
SCOPES = "user.info.basic,user.info.stats,video.list"
AUTH_URL = "https://www.tiktok.com/v2/auth/authorize/"
TOKEN_URL = "https://open.tiktokapis.com/v2/oauth/token/"
API = "https://open.tiktokapis.com/v2"
HANDLE = __import__("shared.kit", fromlist=["x"]).personal("social_media_manager", "tiktok_handle", "")   # from setup


def _env(name: str) -> str:
    try:
        from dotenv import dotenv_values
        v = (dotenv_values(ROOT / ".env").get(name) or "").strip()
        if v:
            return v
    except Exception:
        pass
    return (os.environ.get(name) or "").strip()


def configured() -> bool:
    return bool(_env("TIKTOK_CLIENT_KEY") and _env("TIKTOK_CLIENT_SECRET") and _env("TIKTOK_STATS_REDIRECT_URI"))


def _load() -> dict:
    try:
        return json.loads(TOKENS.read_text())
    except Exception:
        return {}


def _save(d: dict) -> None:
    TOKENS.parent.mkdir(exist_ok=True)
    TOKENS.write_text(json.dumps(d, indent=1))
    try:
        os.chmod(TOKENS, 0o600)
    except Exception:
        pass


def connected() -> bool:
    return bool(_load().get("refresh_token"))


def connect_url() -> str:
    if not configured():
        raise RuntimeError("TikTok app isn't set up yet: TIKTOK_CLIENT_KEY, TIKTOK_CLIENT_SECRET and "
                           "TIKTOK_STATS_REDIRECT_URI must be filled in Jarvis's .env.")
    d = _load()
    d["state"] = secrets.token_urlsafe(16)
    d["state_at"] = time.time()
    _save(d)
    q = {"client_key": _env("TIKTOK_CLIENT_KEY"), "scope": SCOPES, "response_type": "code",
         "redirect_uri": _env("TIKTOK_STATS_REDIRECT_URI"), "state": d["state"]}
    return AUTH_URL + "?" + urllib.parse.urlencode(q)


def _token_request(form: dict) -> dict:
    form = {"client_key": _env("TIKTOK_CLIENT_KEY"), "client_secret": _env("TIKTOK_CLIENT_SECRET"), **form}
    r = httpx.post(TOKEN_URL, data=form, timeout=30,
                   headers={"Content-Type": "application/x-www-form-urlencoded", "Cache-Control": "no-cache"})
    j = r.json()
    if r.status_code != 200 or not j.get("access_token"):
        raise RuntimeError(f"TikTok sign-in failed: {j.get('error_description') or j.get('error') or r.text[:200]}")
    d = _load()
    d.update(access_token=j["access_token"], refresh_token=j.get("refresh_token") or d.get("refresh_token"),
             open_id=j.get("open_id") or d.get("open_id"), scope=j.get("scope", d.get("scope")),
             expires_at=time.time() + int(j.get("expires_in") or 86400) - 300,
             refresh_expires_at=time.time() + int(j.get("refresh_expires_in") or 31536000))
    d.pop("state", None)
    _save(d)
    return d


def finish(code: str, state: str) -> dict:
    d = _load()
    if not d.get("state") or state != d.get("state"):
        raise RuntimeError("This sign-in link is old or didn't come from Jarvis. Click Connect TikTok again.")
    return _token_request({"code": code, "grant_type": "authorization_code",
                           "redirect_uri": _env("TIKTOK_STATS_REDIRECT_URI")})


def _access_token() -> str:
    d = _load()
    if not d.get("refresh_token"):
        raise RuntimeError("TikTok isn't connected yet.")
    if time.time() >= float(d.get("expires_at") or 0):
        d = _token_request({"grant_type": "refresh_token", "refresh_token": d["refresh_token"]})
    return d["access_token"]


def _check(r: httpx.Response) -> dict:
    j = r.json()
    err = (j.get("error") or {})
    if err.get("code") not in (None, "", "ok"):
        raise RuntimeError(f"TikTok: {err.get('code')} {err.get('message', '')[:160]}")
    return j.get("data") or {}


def account() -> dict:
    tok = _access_token()
    r = httpx.get(f"{API}/user/info/", params={"fields": "open_id,display_name,follower_count,following_count,likes_count,video_count"},
                  headers={"Authorization": f"Bearer {tok}"}, timeout=30)
    return (_check(r).get("user") or {})


def videos(limit: int = 500) -> list[dict]:
    tok = _access_token()
    fields = "id,title,video_description,create_time,share_url,view_count,like_count,comment_count,share_count"
    out, cursor = [], None
    while len(out) < limit:
        body = {"max_count": 20}
        if cursor:
            body["cursor"] = cursor
        r = httpx.post(f"{API}/video/list/", params={"fields": fields}, json=body,
                       headers={"Authorization": f"Bearer {tok}", "Content-Type": "application/json"}, timeout=30)
        data = _check(r)
        for v in data.get("videos") or []:
            vid = str(v.get("id"))
            out.append({"id": vid, "desc": v.get("video_description") or v.get("title") or "",
                        "url": f"https://www.tiktok.com/@{HANDLE}/video/{vid}",
                        "views": int(v.get("view_count") or 0), "likes": int(v.get("like_count") or 0),
                        "comments": int(v.get("comment_count") or 0), "shares": int(v.get("share_count") or 0),
                        "created": v.get("create_time")})
        if not data.get("has_more"):
            break
        cursor = data.get("cursor")
    return out


def note_error(msg: str) -> None:
    d = _load()
    d["last_error"], d["last_error_at"] = msg[:300], time.time()
    _save(d)


def clear_error() -> None:
    d = _load()
    if d.pop("last_error", None) is not None:
        d.pop("last_error_at", None)
        _save(d)


def renewal_needed() -> str:
    """A reason __OWNER__ needs to click Connect TikTok again, or '' if all is well."""
    if not configured():
        return ""
    d = _load()
    if not d.get("refresh_token"):
        return "TikTok isn't connected — Jarvis can't read exact TikTok views."
    left = (float(d.get("refresh_expires_at") or 0) - time.time()) / 86400
    if left < 14:
        return f"TikTok's connection {'expired' if left <= 0 else f'expires in {int(left)} days'} — reconnect so view counts stay exact."
    if d.get("last_error") and time.time() - float(d.get("last_error_at") or 0) < 6 * 3600:
        return "TikTok stopped answering Jarvis (" + d["last_error"][:80] + ") — reconnect TikTok."
    return ""

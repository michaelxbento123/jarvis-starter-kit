"""Zernio (formerly Late) — posts approved videos to __OWNER__'s TikTok and
YouTube Shorts accounts (the social page). Zernio's apps are already approved
by both platforms, so posts can be public right away.

Docs: https://docs.zernio.com  (auth: Bearer ZERNIO_API_KEY)
Flow: presign -> PUT file -> POST /v1/posts with mediaItems + per-platform settings.
"""
from __future__ import annotations

import os
from pathlib import Path

import httpx

BASE = "https://zernio.com/api/v1"


class ZernioError(Exception):
    pass


def _key() -> str:
    k = os.environ.get("ZERNIO_API_KEY", "").strip()
    if not k:
        raise ZernioError("ZERNIO_API_KEY isn't set in ~/your Jarvis folder/.env yet.")
    return k


def _req(method: str, path: str, **kw) -> dict:
    r = httpx.request(method, BASE + path, headers={"Authorization": f"Bearer {_key()}"}, timeout=60, **kw)
    if r.status_code >= 400:
        raise ZernioError(f"Zernio {method} {path} -> {r.status_code}: {r.text[:400]}")
    return r.json() if r.content else {}


def accounts() -> dict[str, dict]:
    """{'tiktok': {...}, 'youtube': {...}} for the active connected accounts."""
    data = _req("GET", "/accounts")
    items = data.get("accounts", data if isinstance(data, list) else [])
    out = {}
    for a in items:
        if a.get("isActive", True) and a.get("platform") in ("tiktok", "youtube"):
            a["_id"] = a.get("_id") or a.get("id")   # docs show both spellings
            out.setdefault(a["platform"], a)
    return out


def tiktok_creator_info(account_id: str) -> dict:
    return _req("GET", f"/accounts/{account_id}/tiktok/creator-info")


def _find_options(obj):
    """Find TikTok's privacy-level list wherever Zernio nests it."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k.lower().replace("_", "") in ("privacyleveloptions", "privacyoptions", "privacylevels") and isinstance(v, list):
                # Zernio returns [{"value": "PUBLIC_TO_EVERYONE", "label": ...}]; TikTok returns plain strings
                return [o.get("value") if isinstance(o, dict) else o for o in v]
            found = _find_options(v)
            if found is not None:
                return found
    elif isinstance(obj, list):
        for v in obj:
            found = _find_options(v)
            if found is not None:
                return found
    return None


def tiktok_privacy_options(account_id: str) -> list[str]:
    return _find_options(tiktok_creator_info(account_id)) or []


def upload(path: Path) -> str:
    size = path.stat().st_size
    p = _req("POST", "/media/presign", json={"filename": path.name, "contentType": "video/mp4", "size": size})
    with open(path, "rb") as f:
        r = httpx.put(p["uploadUrl"], content=f.read(), headers={"Content-Type": "video/mp4"}, timeout=600)
    if r.status_code >= 400:
        raise ZernioError(f"Upload failed: {r.status_code} {r.text[:200]}")
    return p["publicUrl"]


def post_video(video: Path, caption: str, title: str, hashtags: list[str], test: bool = False,
               idempotency_key: str | None = None, media_url: str | None = None) -> dict:
    """Post to TikTok + YouTube Shorts. test=True posts privately (only __OWNER__ sees it).
    NEVER DOUBLE-POSTS (Oct 22): the same idempotency_key (one per draft) makes Zernio return the original post on a
    retry instead of creating a new one, and media_url reuses the already-uploaded file so Zernio's own duplicate
    check (same account + same content + same media) also catches it."""
    accts = accounts()
    if not accts:
        raise ZernioError("No TikTok or YouTube account is connected in Zernio yet.")
    url = media_url or upload(video)
    tags = [h.lstrip("#") for h in hashtags][:15]
    text = f"{caption}\n\n{' '.join('#' + t for t in tags)}".strip()
    platforms = []
    skip_tiktok = False
    if "tiktok" in accts:
        a = accts["tiktok"]
        opts = tiktok_privacy_options(a["_id"])
        want = "SELF_ONLY" if test else "PUBLIC_TO_EVERYONE"
        skip_tiktok = test and opts and want not in opts   # TikTok offers no private option for this account
        if opts and want not in opts and not skip_tiktok:
            raise ZernioError(f"TikTok won't allow {want} for this account right now (allowed: {opts}). "
                              "Check the account is public and not a Business account.")
    if "tiktok" in accts and not skip_tiktok:
        platforms.append({"platform": "tiktok", "accountId": a["_id"], "platformSpecificData": {"tiktokSettings": {
            "privacy_level": want, "allow_comment": True, "allow_duet": True, "allow_stitch": True,
            "video_made_with_ai": True,            # AI voiceover — TikTok's AI-generated content label
            "commercialContentType": "none", "draft": False,
            "content_preview_confirmed": True,     # __OWNER__ reviewed and approved this exact video
            "express_consent_given": True}}})
    if "youtube" in accts:
        platforms.append({"platform": "youtube", "accountId": accts["youtube"]["_id"], "platformSpecificData": {
            "title": title[:100], "visibility": "private" if test else "public", "categoryId": "27",
            "madeForKids": False, "containsSyntheticMedia": True}})
    body = {"content": text, "tags": tags, "mediaItems": [{"url": url, "type": "video"}],
            "platforms": platforms, "publishNow": True}
    headers = {"Authorization": f"Bearer {_key()}"}
    if idempotency_key:
        headers["Idempotency-Key"] = idempotency_key[:255]
    r = httpx.post(BASE + "/posts", headers=headers, json=body, timeout=180)
    if r.status_code == 409:   # already posted (duplicate content) or the first request is still being processed
        try:
            j = r.json()
        except Exception:
            j = {}
        existing = ((j.get("details") or {}).get("existingPostId")) or (j.get("post") or {}).get("_id")
        if existing:
            return {"post_id": existing, "status": "already_posted", "platforms": [p.get("platform") for p in platforms],
                    "test": test, "media_url": url, "note": "Zernio says this exact post already exists — not posted again."}
        raise ZernioError(f"Zernio is still processing the first attempt (409) — will check again: {r.text[:200]}")
    if r.status_code >= 400:
        raise ZernioError(f"Zernio POST /posts -> {r.status_code}: {r.text[:400]}")
    res = r.json() if r.content else {}
    post = res.get("post", res)
    return {"post_id": post.get("_id"), "status": post.get("status"), "media_url": url,
            "platforms": [p.get("platform") for p in platforms], "test": test,
            **({"note": "TikTok skipped: it only allows public posts on this account, so the private test went to YouTube only."} if skip_tiktok else {})}


def list_posts(from_date: str, platform: str | None = None, limit: int = 200) -> list[dict]:
    """Every post Zernio made since from_date (YYYY-MM-DD), including copies Jarvis lost track of after a timeout."""
    out, page = [], 1
    while len(out) < limit:
        params = {"fromDate": from_date, "limit": 100, "page": page, "sortBy": "created-desc"}
        if platform:
            params["platform"] = platform
        data = _req("GET", "/posts", params=params)
        items = data.get("posts") or data.get("data") or (data if isinstance(data, list) else [])
        out += items
        if len(items) < 100:
            break
        page += 1
    return out[:limit]


def post_status(post_id: str) -> dict:
    p = _req("GET", f"/posts/{post_id}")
    p = p.get("post", p)
    return {"status": p.get("status"), "platforms": [
        {"platform": x.get("platform"), "status": x.get("status"), "url": x.get("platformPostUrl"),
         "error": x.get("errorMessage") or x.get("error")} for x in p.get("platforms", [])]}


_METRICS = {"views": "views", "plays": "views", "videoviews": "views", "impressions": "impressions", "reach": "reach",
            "likes": "likes", "comments": "comments", "shares": "shares", "saves": "saves",
            "engagementrate": "engagement_rate", "followersgained": "followers_gained"}


def _collect(obj, into: dict):
    if isinstance(obj, dict):
        for k, v in obj.items():
            key = _METRICS.get(k.lower().replace("_", ""))
            if key and isinstance(v, (int, float)) and not isinstance(v, bool):
                into.setdefault(key, v)
            elif isinstance(v, (dict, list)):
                _collect(v, into)
    elif isinstance(obj, list):
        for v in obj:
            _collect(v, into)


def post_analytics(post_id: str) -> dict:
    """Views / likes / comments / shares for one posted video, per platform when Zernio splits them.
    Numbers usually appear a few hours after posting and refresh through the day."""
    data = _req("GET", "/analytics", params={"postId": post_id})
    out: dict = {"total": {}, "platforms": {}}
    plats = None
    for k in ("platforms", "platformAnalytics", "byPlatform"):
        cand = data.get(k) or (data.get("analytics") or {}).get(k) if isinstance(data, dict) else None
        if cand:
            plats = cand
            break
    if isinstance(plats, dict):
        plats = [{"platform": k, **(v if isinstance(v, dict) else {})} for k, v in plats.items()]
    for x in plats or []:
        if isinstance(x, dict):
            m: dict = {}
            _collect(x, m)
            out["platforms"][x.get("platform", "?")] = m
            if x.get("platformPostUrl"):
                m["url"] = x["platformPostUrl"]
    _collect(data.get("analytics", data) if isinstance(data, dict) else data, out["total"])
    if not out["total"] and not out["platforms"]:
        out["raw"] = str(data)[:400]
    return out

"""TikTok Content Posting API client — build-spec Section 5.

Same "never hardcode an account" rule as shared/clients/meta.py: every
function takes an account_id and pulls its token from the connected_accounts
table, so posting logic loops over "all connected TikTok accounts" and
adding a new one is just another OAuth round-trip, not a code change.
"""
from __future__ import annotations

import os

import httpx

from shared.clients import require_env
from shared import state_store

API_BASE = "https://open.tiktokapis.com/v2"

_CLIENT_KEY = os.environ.get("TIKTOK_CLIENT_KEY")
_CLIENT_SECRET = os.environ.get("TIKTOK_CLIENT_SECRET")


def oauth_url(redirect_uri: str, state: str) -> str:
    require_env("TikTok", TIKTOK_CLIENT_KEY=_CLIENT_KEY)
    scopes = "user.info.basic,video.publish,video.upload"
    return (
        "https://www.tiktok.com/v2/auth/authorize/"
        f"?client_key={_CLIENT_KEY}&redirect_uri={redirect_uri}&state={state}"
        f"&scope={scopes}&response_type=code"
    )


def exchange_code_for_account(code: str, redirect_uri: str) -> dict:
    require_env("TikTok", TIKTOK_CLIENT_KEY=_CLIENT_KEY, TIKTOK_CLIENT_SECRET=_CLIENT_SECRET)
    with httpx.Client(timeout=30) as client:
        resp = client.post(f"{API_BASE}/oauth/token/", data={
            "client_key": _CLIENT_KEY, "client_secret": _CLIENT_SECRET,
            "code": code, "grant_type": "authorization_code", "redirect_uri": redirect_uri,
        }).json()
        info = client.get(f"{API_BASE}/user/info/", headers={
            "Authorization": f"Bearer {resp['access_token']}"
        }, params={"fields": "open_id,display_name"}).json()

    user = info.get("data", {}).get("user", {})
    return {
        "platform": "tiktok",
        "account_id": resp.get("open_id", user.get("open_id")),
        "display_name": user.get("display_name"),
        "access_token": resp["access_token"],
        "status": "active",
    }


def _token_for(account_id: str) -> str:
    for acct in state_store.list_connected_accounts(platform="tiktok"):
        if acct["account_id"] == account_id:
            return acct["access_token"]
    raise ValueError(f"no connected TikTok account with id {account_id}")


def publish_video(account_id: str, video_url: str, caption: str) -> dict:
    """Uses PULL_FROM_URL source so we don't need to proxy video bytes
    through our own server — TikTok fetches video_url directly. video_url
    must be a publicly reachable https URL to a verified domain per TikTok's
    domain verification requirement."""
    token = _token_for(account_id)
    with httpx.Client(timeout=30) as client:
        resp = client.post(
            f"{API_BASE}/post/publish/video/init/",
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
            json={
                "post_info": {"title": caption, "privacy_level": "PUBLIC_TO_EVERYONE"},
                "source_info": {"source": "PULL_FROM_URL", "video_url": video_url},
            },
        ).json()
    if "error" in resp and resp["error"].get("code") != "ok":
        return {"status": "failed", "error": resp["error"]}
    return {"status": "posted", "publish_id": resp.get("data", {}).get("publish_id")}

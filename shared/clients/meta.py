"""Meta Graph API client — Instagram + Facebook, build-spec Section 5.

Single OAuth (Meta Business login) covers both platforms. This module never
hardcodes a page/account id — every function takes an account_id and reads
its access_token from shared.state_store's connected_accounts table, so
scaling 0 -> 1 -> N accounts per platform is zero code changes, per the
spec's "account onboarding" requirement.
"""
from __future__ import annotations

import os

import httpx

from shared.clients import require_env
from shared import state_store

GRAPH_VERSION = "v21.0"
GRAPH_BASE = f"https://graph.facebook.com/{GRAPH_VERSION}"

_APP_ID = os.environ.get("META_APP_ID")
_APP_SECRET = os.environ.get("META_APP_SECRET")


def oauth_url(redirect_uri: str, state: str) -> str:
    """Voice-triggerable connection flow entry point: 'Jarvis, connect my
    new Instagram' -> bridge opens this URL -> user authorizes -> Meta
    redirects to redirect_uri with a `code` -> exchange_code_for_account()."""
    require_env("Meta", META_APP_ID=_APP_ID)
    scopes = "instagram_basic,instagram_content_publish,pages_show_list,pages_manage_posts"
    return (
        f"https://www.facebook.com/{GRAPH_VERSION}/dialog/oauth"
        f"?client_id={_APP_ID}&redirect_uri={redirect_uri}&state={state}&scope={scopes}"
    )


def exchange_code_for_account(code: str, redirect_uri: str) -> list[dict]:
    """Returns one ConnectedAccount-shaped dict per Page/IG account the user
    authorized (a single login can grant access to several pages)."""
    require_env("Meta", META_APP_ID=_APP_ID, META_APP_SECRET=_APP_SECRET)
    with httpx.Client(timeout=30) as client:
        token_resp = client.get(f"{GRAPH_BASE}/oauth/access_token", params={
            "client_id": _APP_ID, "client_secret": _APP_SECRET,
            "redirect_uri": redirect_uri, "code": code,
        }).json()
        user_token = token_resp["access_token"]

        pages_resp = client.get(f"{GRAPH_BASE}/me/accounts", params={"access_token": user_token}).json()

    accounts = []
    for page in pages_resp.get("data", []):
        accounts.append({
            "platform": "facebook",
            "account_id": page["id"],
            "display_name": page.get("name"),
            "access_token": page["access_token"],
            "status": "active",
        })
        ig_id = page.get("instagram_business_account", {}).get("id")
        if ig_id:
            accounts.append({
                "platform": "instagram",
                "account_id": ig_id,
                "display_name": page.get("name"),
                "access_token": page["access_token"],
                "status": "active",
            })
    return accounts


def _token_for(account_id: str) -> str:
    for acct in state_store.list_connected_accounts():
        if acct["account_id"] == account_id:
            return acct["access_token"]
    raise ValueError(f"no connected account with id {account_id}")


def publish_instagram_post(account_id: str, image_url: str, caption: str) -> dict:
    token = _token_for(account_id)
    with httpx.Client(timeout=30) as client:
        container = client.post(f"{GRAPH_BASE}/{account_id}/media", data={
            "image_url": image_url, "caption": caption, "access_token": token,
        }).json()
        if "id" not in container:
            return {"status": "failed", "error": container}
        published = client.post(f"{GRAPH_BASE}/{account_id}/media_publish", data={
            "creation_id": container["id"], "access_token": token,
        }).json()
    return {"status": "posted", "media_id": published.get("id")}


def publish_facebook_post(account_id: str, message: str, link: str | None = None) -> dict:
    token = _token_for(account_id)
    data = {"message": message, "access_token": token}
    if link:
        data["link"] = link
    with httpx.Client(timeout=30) as client:
        resp = client.post(f"{GRAPH_BASE}/{account_id}/feed", data=data).json()
    if "id" not in resp:
        return {"status": "failed", "error": resp}
    return {"status": "posted", "post_id": resp["id"]}

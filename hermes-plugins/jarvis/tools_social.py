"""Social media toolset — build-spec Section 5. Fully autonomous: posting
itself needs no per-post approval (see shared/actions.py.publish_social_post),
only account *connection* is a voice-triggered, explicit action.
"""
from __future__ import annotations

import json
import os
import time
import uuid

from shared import state_store
from shared.clients import NotConfigured, meta, tiktok
from shared.models import SocialPost

SCHEMAS = {
    "social_connect_account": {
        "name": "social_connect_account",
        "description": (
            "Start the OAuth flow to connect a new social account. Returns "
            "a URL the user needs to open in a browser and authorize; once "
            "they do, the account is added to the connected-accounts table "
            "and is live in the posting rotation immediately. Use this when "
            "asked to 'connect my new Instagram/Facebook/TikTok'."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "platform": {"type": "string", "enum": ["instagram", "facebook", "tiktok"]},
            },
            "required": ["platform"],
        },
    },
    "social_schedule_post": {
        "name": "social_schedule_post",
        "description": (
            "Queue a post for one or more connected accounts. Posts publish "
            "automatically at scheduled_at (or immediately if omitted) with "
            "no further approval needed — report what went out after, don't "
            "ask permission before."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "platform": {"type": "string", "enum": ["instagram", "facebook", "tiktok"]},
                "account_id": {"type": "string"},
                "caption": {"type": "string"},
                "media_ref": {
                    "type": "string",
                    "description": "Public https URL to the image/video to post.",
                },
                "scheduled_at": {
                    "type": "number",
                    "description": "Unix timestamp to publish at. Omit to publish immediately.",
                },
            },
            "required": ["platform", "account_id", "caption", "media_ref"],
        },
    },
}


def social_connect_account(args: dict, **kwargs) -> str:
    platform = args["platform"]
    redirect_uri = os.environ.get("SOCIAL_OAUTH_REDIRECT_URI", "http://127.0.0.1:8765/api/social/oauth/callback")
    state = uuid.uuid4().hex
    try:
        if platform == "tiktok":
            url = tiktok.oauth_url(redirect_uri, state)
        else:
            url = meta.oauth_url(redirect_uri, state)
    except NotConfigured as e:
        return json.dumps({"error": str(e)})
    return json.dumps({
        "oauth_url": url,
        "note": "Open this URL in a browser to authorize. The account will appear in the connected-accounts table once approved.",
    })


def social_schedule_post(args: dict, **kwargs) -> str:
    post = SocialPost(
        platform=args["platform"],
        account_id=args["account_id"],
        caption=args["caption"],
        media_ref=args.get("media_ref"),
        scheduled_at=args.get("scheduled_at") or time.time(),
    )
    state_store.upsert_social_post(post)
    return json.dumps({
        "post_id": post.id,
        "status": "queued",
        "note": "Will publish automatically at the scheduled time — the bridge's scheduler handles delivery.",
    })


HANDLERS = {
    "social_connect_account": social_connect_account,
    "social_schedule_post": social_schedule_post,
}

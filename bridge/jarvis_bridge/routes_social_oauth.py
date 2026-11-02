"""OAuth redirect target for the voice-triggered account-connection flow —
see hermes-plugins/jarvis/tools_social.py:social_connect_account. Meta/TikTok
redirect the browser here after the user authorizes; we exchange the code
and add the account(s) to connected_accounts, live in the posting rotation
immediately (build-spec Section 5's onboarding requirement).
"""
from __future__ import annotations

import os
import time

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import HTMLResponse

from shared import state_store
from shared.clients import NotConfigured, meta, tiktok
from bridge.jarvis_bridge import ws

router = APIRouter(prefix="/api/social/oauth")

_REDIRECT_URI = os.environ.get("SOCIAL_OAUTH_REDIRECT_URI", "http://127.0.0.1:8765/api/social/oauth/callback")


@router.get("/callback")
async def oauth_callback(code: str = Query(...), state: str = Query(...), platform: str = Query("facebook")):
    try:
        if platform == "tiktok":
            accounts = [tiktok.exchange_code_for_account(code, _REDIRECT_URI)]
        else:
            accounts = meta.exchange_code_for_account(code, _REDIRECT_URI)
    except NotConfigured as e:
        raise HTTPException(400, str(e)) from e

    for acct in accounts:
        acct["connected_at"] = time.time()
        state_store.upsert_connected_account(acct)

    # Note: connected_accounts isn't part of SharedState/the WS snapshot
    # (build-spec Section 8 doesn't list it as shared state, only
    # social_queue is) — the UI reads it via GET /api/social/accounts on
    # demand. This broadcast just keeps social_queue-derived views in sync
    # in case a queued post was waiting on this account.
    await ws.broadcast_full_snapshot()

    names = ", ".join(f"{a['platform']}:{a.get('display_name', a['account_id'])}" for a in accounts)
    return HTMLResponse(f"<h1>Connected</h1><p>{names}</p><p>You can close this tab.</p>")

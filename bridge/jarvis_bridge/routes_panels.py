"""Read-only panel data endpoints — Inbox / Ads / Website / Real Estate /
Social. UI panels hit these, never Hermes or external APIs directly, so
the UI and the agent read from the same source of truth (docs/architecture.md).
"""
from __future__ import annotations

from fastapi import APIRouter

from shared import state_store

router = APIRouter(prefix="/api")


@router.get("/state")
def get_state():
    return state_store.get_full_state().model_dump()


@router.get("/inbox")
def get_inbox():
    return [m.model_dump() for m in state_store.list_inbox_messages()]


@router.get("/ads")
def get_ads():
    return state_store.get_ads_accounts().model_dump()


@router.get("/website")
def get_website():
    return state_store.get_website_stats().model_dump()


@router.get("/real-estate/deals")
def get_deals():
    return [d.model_dump() for d in state_store.list_deals()]


@router.get("/social/queue")
def get_social_queue():
    return [p.model_dump() for p in state_store.list_social_queue()]


@router.get("/social/accounts")
def get_connected_accounts():
    # access_token is stripped — the UI never needs it and shouldn't see it.
    return [
        {k: v for k, v in acct.items() if k != "access_token"}
        for acct in state_store.list_connected_accounts()
    ]

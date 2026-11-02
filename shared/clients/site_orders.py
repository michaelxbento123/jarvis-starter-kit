"""Custom site orders client — build-spec Section 6 (orders half of the website module).

There's no off-the-shelf platform API for a custom-built site, so this
wraps whatever internal endpoint the site exposes (spec's suggested shape:
`GET /api/orders/today` behind an API key). The URL and key are both env
config so this file doesn't need to change once that endpoint exists —
only .env does.
"""
from __future__ import annotations

import os

import httpx

from shared.clients import require_env

_BASE_URL = os.environ.get("SITE_ORDERS_API_URL")
_API_KEY = os.environ.get("SITE_ORDERS_API_KEY")


def pull_today_orders() -> dict:
    """Expected upstream response shape (adjust to match your actual
    endpoint): {"orders": <int>, "revenue": <float>}."""
    require_env("Site orders API", SITE_ORDERS_API_URL=_BASE_URL, SITE_ORDERS_API_KEY=_API_KEY)
    with httpx.Client(timeout=15) as client:
        resp = client.get(
            f"{_BASE_URL.rstrip('/')}/orders/today",
            headers={"Authorization": f"Bearer {_API_KEY}"},
        )
        resp.raise_for_status()
        return resp.json()

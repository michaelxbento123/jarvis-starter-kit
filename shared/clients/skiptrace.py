"""Skip-tracing provider client — build-spec Section 7.

Deed/tax records give an owner's name for free; phone/email/current mailing
address needs a licensed skip-tracing service. This wraps whichever one you
pick (BatchSkipTracing, PropertyRadar, PropStream all have HTTP APIs) behind
one function so the real_estate toolset doesn't care which provider is live.
Only BatchSkipTracing is implemented concretely below since it has the
simplest API of the three; swap the request/response mapping in
`_batch_skip_tracing` if you pick PropertyRadar or PropStream instead.
"""
from __future__ import annotations

import os

import httpx

from shared.clients import require_env

_PROVIDER = os.environ.get("SKIP_TRACE_PROVIDER", "batchskiptracing")
_API_KEY = os.environ.get("SKIP_TRACE_API_KEY")


def skip_trace_owner(owner_name: str, last_known_address: str) -> dict:
    """Returns {phones: [...], emails: [...], mailing_address: str | None}.
    Costs money per lookup on every provider — callers should only invoke
    this for deals that already pass the cheap public-record filters
    (see shared/real_estate.py), not for every parcel in a county."""
    if _PROVIDER == "batchskiptracing":
        return _batch_skip_tracing(owner_name, last_known_address)
    raise NotImplementedError(
        f"SKIP_TRACE_PROVIDER={_PROVIDER} has no client implementation yet — "
        f"add one alongside _batch_skip_tracing in this file."
    )


def _batch_skip_tracing(owner_name: str, last_known_address: str) -> dict:
    require_env("Skip tracing", SKIP_TRACE_API_KEY=_API_KEY)
    with httpx.Client(timeout=30) as client:
        resp = client.post(
            "https://api.batchskiptracing.com/v1/trace",
            headers={"Authorization": f"Bearer {_API_KEY}"},
            json={"name": owner_name, "address": last_known_address},
        )
        resp.raise_for_status()
        data = resp.json()
    return {
        "phones": data.get("phones", []),
        "emails": data.get("emails", []),
        "mailing_address": data.get("mailing_address"),
    }

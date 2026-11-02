"""Google Ads toolset — build-spec Section 4. Reporting + proposals only;
no tool here ever mutates a campaign. See shared/actions.py's
_do_ads_mutate for why that's a deliberate gap, not an oversight.
"""
from __future__ import annotations

import json
import os

from shared import state_store
from shared.clients import NotConfigured, google_ads
from shared.models import AdsAccountMetrics, PendingApproval

SCHEMAS = {
    "ads_pull_report": {
        "name": "ads_pull_report",
        "description": "Pull spend/conversions/CTR/CPA for a Google Ads account (main or brand) and refresh the Ads panel.",
        "parameters": {
            "type": "object",
            "properties": {
                "account": {"type": "string", "enum": ["main", "brand"]},
            },
            "required": ["account"],
        },
    },
    "ads_get_suggestions": {
        "name": "ads_get_suggestions",
        "description": (
            "Analyze an account for underperforming keywords, budget "
            "pacing, or CPA drift, and queue any findings as a pending "
            "approval for the user to review — never applies changes directly."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "account": {"type": "string", "enum": ["main", "brand"]},
            },
            "required": ["account"],
        },
    },
}

_CUSTOMER_IDS = {
    "main": os.environ.get("GOOGLE_ADS_CUSTOMER_ID_MAIN"),
    "brand": os.environ.get("GOOGLE_ADS_CUSTOMER_ID_BRAND"),
}


def _customer_id(account: str) -> str:
    cid = _CUSTOMER_IDS.get(account)
    if not cid:
        raise ValueError(
            f"no GOOGLE_ADS_CUSTOMER_ID_{account.upper()} configured — see docs/credentials.md"
        )
    return cid


def ads_pull_report(args: dict, **kwargs) -> str:
    account = args["account"]
    try:
        cid = _customer_id(account)
        metrics = google_ads.pull_account_metrics(cid)
    except (NotConfigured, ValueError) as e:
        return json.dumps({"error": str(e)})

    accounts = state_store.get_ads_accounts()
    if account == "main":
        accounts.main = AdsAccountMetrics(**metrics)
    else:
        accounts.brand = AdsAccountMetrics(**metrics)
    state_store.set_ads_accounts(accounts)
    return json.dumps(metrics)


def ads_get_suggestions(args: dict, **kwargs) -> str:
    account = args["account"]
    try:
        cid = _customer_id(account)
        suggestions = google_ads.find_optimization_suggestions(cid)
    except (NotConfigured, ValueError) as e:
        return json.dumps({"error": str(e)})

    approval_ids = []
    for s in suggestions:
        approval = PendingApproval(
            kind="ads_mutate",
            summary=f"[{account}] {s['reason']}",
            payload=s,
        )
        state_store.create_pending_approval(approval)
        approval_ids.append(approval.id)

    return json.dumps({"suggestions": suggestions, "approval_ids": approval_ids})


HANDLERS = {
    "ads_pull_report": ads_pull_report,
    "ads_get_suggestions": ads_get_suggestions,
}

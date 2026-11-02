"""Ads Strategist's full view of the Google Ads accounts (read-only), plus
its single permitted write: fixing policy-flagged ad text
(shared/clients/google_ads_policy.py holds the guardrails).
Accounts are the same "main"/"brand" pair as tools_ads.py; every report
includes the account's real name so it's clear which business it is.
"""
from __future__ import annotations

import json

from shared.clients import google_ads_insights as gi
from shared.clients import google_ads_policy as gp
from shared import ads_analysis as aa

from .tools_ads import _customer_id

_ACCOUNT = {"type": "string", "enum": ["main", "brand"], "description": "Which Google Ads account."}
_DAYS = {"type": "integer", "description": "Days to look back, through yesterday. Default 30."}

SCHEMAS = {
    "ads_campaign_report": {
        "name": "ads_campaign_report",
        "description": "Per-campaign cost, clicks, conversions, revenue, ROAS, CPA, CTR, conversion rate, budget, bidding and impression share, with the same-length previous period for comparison.",
        "parameters": {"type": "object", "properties": {"account": _ACCOUNT, "days": _DAYS}, "required": ["account"]},
    },
    "ads_search_terms": {
        "name": "ads_search_terms",
        "description": "What people actually searched before clicking, ranked by cost, with conversions and ROAS, plus total spend on terms with zero conversions.",
        "parameters": {"type": "object", "properties": {"account": _ACCOUNT, "days": _DAYS, "limit": {"type": "integer"}}, "required": ["account"]},
    },
    "ads_keywords": {
        "name": "ads_keywords",
        "description": "Keyword performance ranked by cost: match type, quality score, CTR, conversions, ROAS.",
        "parameters": {"type": "object", "properties": {"account": _ACCOUNT, "days": _DAYS, "limit": {"type": "integer"}}, "required": ["account"]},
    },
    "ads_policy_issues": {
        "name": "ads_policy_issues",
        "description": "Ads Google has disapproved or limited for policy, with the policy topic, the flagged evidence text, and the ad's headlines/descriptions.",
        "parameters": {"type": "object", "properties": {"account": _ACCOUNT}, "required": ["account"]},
    },
    "ads_query": {
        "name": "ads_query",
        "description": "Run any read-only Google Ads Query Language (GAQL) SELECT for data the other tools don't cover (ad groups, devices, locations, hours, assets, conversions actions, etc.).",
        "parameters": {"type": "object", "properties": {"account": _ACCOUNT, "gaql": {"type": "string"}}, "required": ["account", "gaql"]},
    },
    "ads_fix_policy_text": {
        "name": "ads_fix_policy_text",
        "description": (
            "Fix a policy-flagged responsive search ad by replacing the specific headline/description text "
            "that caused the problem. Only works on ads currently DISAPPROVED or APPROVED_LIMITED; only swaps "
            "existing text one-for-one (headline max 30 chars, description max 90). Google validates it first. "
            "Max 5 per day. Logged with before/after. Use only when the policy evidence points at specific wording."
        ),
        "parameters": {"type": "object", "properties": {
            "account": _ACCOUNT,
            "ad_id": {"type": "integer"},
            "replacements": {"type": "object", "additionalProperties": {"type": "string"},
                             "description": "Map of exact current text -> compliant new text."},
            "reason": {"type": "string", "description": "Which policy issue this fixes and why the new wording complies."},
        }, "required": ["account", "ad_id", "replacements", "reason"]},
    },
    "ads_google_recommendations": {
        "name": "ads_google_recommendations",
        "description": ("Google Ads' own Recommendations for both accounts (what the Recommendations page shows): plain-English "
                        "summary, campaign, suggested amounts (budget, keyword, bid) and Google's estimated weekly impact "
                        "(extra clicks, sales, cost), plus the optimization score. refresh=true pulls them fresh. Read-only — "
                        "judge each one by cost per sale; many mainly raise spend."),
        "parameters": {"type": "object", "properties": {"refresh": {"type": "boolean"}}},
    },
    "ads_profit_check": {
        "name": "ads_profit_check",
        "description": ("THE scorecard, straight from Google Ads: ad spend, sales (conversions), cost per sale, clicks and CPC, "
                        "for the period vs the one before, plus the same per campaign. "
                        "Run this first in every report."),
        "parameters": {"type": "object", "properties": {"account": _ACCOUNT, "days": _DAYS}, "required": ["account"]},
    },
    "ads_wasted_spend": {
        "name": "ads_wasted_spend",
        "description": ("Wasted-spend audit: search terms and keywords that spent money with ZERO sales, split into clear "
                        "waste (spent more than the account's average cost per sale, or 20+ clicks) and a watch list, the total wasted, a "
                        "ready-to-paste negative keyword list, and click-by-click steps for __OWNER__."),
        "parameters": {"type": "object", "properties": {"account": _ACCOUNT, "days": _DAYS}, "required": ["account"]},
    },
    "ads_tracking_health": {
        "name": "ads_tracking_health",
        "description": ("Is Google recording sales correctly? Checks the conversion actions (a real purchase action, no "
                        "double counting, non-sales actions inflating 'conversions', missing sale values) and whether "
                        "sales have stopped being recorded while clicks continue. Tells you if the numbers can be trusted."),
        "parameters": {"type": "object", "properties": {"account": _ACCOUNT}, "required": ["account"]},
    },
    "ads_segments": {
        "name": "ads_segments",
        "description": ("Spend, clicks, sales, cost per sale and CPC broken down by device, location, "
                        "hour of day, weekday, or individual ad."),
        "parameters": {"type": "object", "properties": {
            "account": _ACCOUNT, "by": {"type": "string", "enum": ["device", "location", "hour", "weekday", "ad"]},
            "days": _DAYS}, "required": ["account", "by"]},
    },
    "ads_save_deep_dive": {
        "name": "ads_save_deep_dive",
        "description": "Save the finished weekly deep dive so __OWNER__ can read it on his dashboard (Ads Strategist card).",
        "parameters": {"type": "object", "properties": {"text": {"type": "string", "description": "The full deep dive, plain text."}},
                       "required": ["text"]},
    },
    "ads_owner_report_draft": {
        "name": "ads_owner_report_draft",
        "description": ("Save a monthly owner report for THE OWNER TO REVIEW on his Jarvis dashboard (never emailed to the "
                        "owner; __OWNER__ reads it there, sends notes, and puts it in his Gmail himself when he's happy). "
                        "Plain English, real numbers. When rewriting a report from __OWNER__'s notes, pass its report_id "
                        "as revises so the new version replaces the old one."),
        "parameters": {"type": "object", "properties": {
            "account": _ACCOUNT,
            "subject": {"type": "string"},
            "body": {"type": "string", "description": "The full email, signed as __OWNER__."},
            "revises": {"type": "string", "description": "report_id of the report being rewritten, if any."}},
            "required": ["account", "subject", "body"]},
    },
}


def _owner_draft(a: dict) -> dict:
    """Owner reports wait on the Jarvis dashboard (Ads Strategist card) for __OWNER__'s review.
    data/owner_reports/<id>.json keeps every version; Gmail only gets it when he clicks the button."""
    import time
    import uuid
    from pathlib import Path
    root = Path(__file__).resolve().parents[2]
    d = root / "data" / "owner_reports"
    d.mkdir(parents=True, exist_ok=True)
    from shared.kit import ADS_NAMES as names
    rid = a.get("revises") or f"{time.strftime('%Y-%m')}-{a['account']}-{uuid.uuid4().hex[:4]}"
    p = d / f"{rid}.json"
    rec = json.loads(p.read_text()) if p.exists() else {"id": rid, "account": a["account"],
                                                       "business": names.get(a["account"], a["account"]),
                                                       "month": time.strftime("%B %Y", time.localtime(time.time() - 15 * 86400)),
                                                       "created": time.strftime("%Y-%m-%d %H:%M"), "versions": []}
    if rec.get("body"):
        rec["versions"].append({"subject": rec["subject"], "body": rec["body"], "note": rec.get("note"),
                                "saved": rec.get("updated") or rec["created"]})
    rec.update(subject=a["subject"], body=a["body"], status="ready", updated=time.strftime("%Y-%m-%d %H:%M"))
    p.write_text(json.dumps(rec, indent=1))
    return {"saved_for_review": True, "report_id": rid,
            "next": "Tell __OWNER__ the report is on his Jarvis dashboard under the Ads Strategist, ready to review."}


def _save_deep_dive(a: dict) -> dict:
    import time
    from pathlib import Path
    d = Path(__file__).resolve().parents[2] / "journal" / "ads"
    d.mkdir(parents=True, exist_ok=True)
    p = d / f"deep-dive-{time.strftime('%Y-%m-%d')}.md"
    p.write_text(a["text"].strip() + "\n")
    return {"saved": True, "next": "Tell __OWNER__ this week's deep dive is ready on his dashboard (Ads Strategist card)."}


def _wrap(fn):
    def handler(args: dict, **kwargs) -> str:
        try:
            return json.dumps(fn(args), default=str)
        except gp.PolicyFixRefused as e:
            return json.dumps({"refused": str(e)})
        except Exception as e:
            return json.dumps({"error": f"{type(e).__name__}: {e}"[:600]})
    return handler


def _google_recs(a):
    from shared import ads_recommendations as ar
    return ar.refresh() if a.get("refresh") or not ar.cached() else ar.cached()


HANDLERS = {
    "ads_google_recommendations": _wrap(_google_recs),
    "ads_campaign_report": _wrap(lambda a: gi.campaign_report(_customer_id(a["account"]), int(a.get("days") or 30))),
    "ads_search_terms": _wrap(lambda a: gi.search_terms(_customer_id(a["account"]), int(a.get("days") or 30), int(a.get("limit") or 40))),
    "ads_keywords": _wrap(lambda a: gi.keywords(_customer_id(a["account"]), int(a.get("days") or 30), int(a.get("limit") or 40))),
    "ads_policy_issues": _wrap(lambda a: gi.policy_issues(_customer_id(a["account"]))),
    "ads_query": _wrap(lambda a: gi.run_query(_customer_id(a["account"]), a["gaql"])),
    "ads_profit_check": _wrap(lambda a: aa.profit_check(a["account"], int(a.get("days") or 30))),
    "ads_wasted_spend": _wrap(lambda a: aa.wasted_spend(a["account"], int(a.get("days") or 30))),
    "ads_tracking_health": _wrap(lambda a: aa.tracking_health(a["account"])),
    "ads_segments": _wrap(lambda a: aa.segments(a["account"], a["by"], int(a.get("days") or 30))),
    "ads_save_deep_dive": _wrap(_save_deep_dive),
    "ads_owner_report_draft": _wrap(_owner_draft),
    "ads_fix_policy_text": _wrap(lambda a: gp.fix_ad_text(_customer_id(a["account"]), int(a["ad_id"]), a.get("replacements") or {}, a.get("reason", ""))),
}

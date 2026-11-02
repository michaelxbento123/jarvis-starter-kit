"""Google's own Recommendations (the "Recommendations" page in Google Ads) for both accounts —
read-only. Each one gets a plain-English explanation and Google's estimated weekly impact
(extra clicks, cost, sales), plus budget/bid amounts when Google gives them. Nothing is applied:
the Ads Strategist judges them (many mainly raise spend) and __OWNER__ decides in Google Ads.
Cached in data/ads_recommendations.json for the dashboard (refreshed every 6 hours)."""
from __future__ import annotations

import json
import time
from pathlib import Path

from shared import ads_analysis as aa
from shared.clients import google_ads_insights as gi

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / "data" / "ads_recommendations.json"

PLAIN = {
    "CAMPAIGN_BUDGET": "Raise the campaign's daily budget (it's limited by budget)",
    "FORECASTING_CAMPAIGN_BUDGET": "Raise the budget for expected busier days ahead",
    "MARGINAL_ROI_CAMPAIGN_BUDGET": "Raise the budget where Google expects more sales per dollar",
    "MOVE_UNUSED_BUDGET": "Move unused budget from one campaign to another",
    "KEYWORD": "Add new keywords",
    "USE_BROAD_MATCH_KEYWORD": "Switch keywords to broad match (shows ads on more searches)",
    "KEYWORD_MATCH_TYPE": "Change keyword match types",
    "TEXT_AD": "Add another ad",
    "RESPONSIVE_SEARCH_AD": "Add a responsive search ad",
    "RESPONSIVE_SEARCH_AD_ASSET": "Add more headlines/descriptions to an ad",
    "RESPONSIVE_SEARCH_AD_IMPROVE_AD_STRENGTH": "Improve an ad's strength (more/better headlines)",
    "IMPROVE_PERFORMANCE_MAX_AD_STRENGTH": "Improve a Performance Max asset group's strength",
    "IMPROVE_DEMAND_GEN_AD_STRENGTH": "Improve a Demand Gen ad's strength",
    "TARGET_CPA_OPT_IN": "Switch bidding to Target CPA (a set cost per sale)",
    "SET_TARGET_CPA": "Set a target cost per sale",
    "RAISE_TARGET_CPA": "Raise the target cost per sale",
    "RAISE_TARGET_CPA_BID_TOO_LOW": "Target cost per sale is too low to get traffic — raise it",
    "TARGET_ROAS_OPT_IN": "Switch bidding to Target ROAS",
    "SET_TARGET_ROAS": "Set a target return on ad spend",
    "LOWER_TARGET_ROAS": "Lower the target return on ad spend",
    "FORECASTING_SET_TARGET_ROAS": "Adjust target ROAS for expected busier days",
    "MAXIMIZE_CONVERSIONS_OPT_IN": "Switch bidding to Maximize Conversions",
    "MAXIMIZE_CONVERSION_VALUE_OPT_IN": "Switch bidding to Maximize Conversion Value",
    "MAXIMIZE_CLICKS_OPT_IN": "Switch bidding to Maximize Clicks",
    "ENHANCED_CPC_OPT_IN": "Turn on Enhanced CPC bidding",
    "SEARCH_PARTNERS_OPT_IN": "Show ads on Google's search partner sites",
    "DISPLAY_EXPANSION_OPT_IN": "Also show search ads on the Display Network",
    "OPTIMIZE_AD_ROTATION": "Let Google rotate ads to the best performer",
    "PERFORMANCE_MAX_OPT_IN": "Create a Performance Max campaign",
    "UPGRADE_SMART_SHOPPING_CAMPAIGN_TO_PERFORMANCE_MAX": "Upgrade Smart Shopping to Performance Max",
    "MIGRATE_DYNAMIC_SEARCH_ADS_CAMPAIGN_TO_PERFORMANCE_MAX": "Move a Dynamic Search Ads campaign to Performance Max",
    "SITELINK_ASSET": "Add sitelinks (extra links under the ad)",
    "CALLOUT_ASSET": "Add callouts (short selling points under the ad)",
    "CALL_ASSET": "Add a phone number to the ads",
    "LEAD_FORM_ASSET": "Add a lead form to the ads",
    "DYNAMIC_IMAGE_EXTENSION_OPT_IN": "Let Google add images from the website to the ads",
    "IMPROVE_GOOGLE_TAG_COVERAGE": "Install the Google tag on more website pages (better tracking)",
    "CUSTOM_AUDIENCE_OPT_IN": "Add a custom audience",
    "SHOPPING_ADD_PRODUCTS_TO_CAMPAIGN": "Add more products to the Shopping campaign",
    "SHOPPING_FIX_DISAPPROVED_PRODUCTS": "Fix disapproved products in Merchant Center",
    "SHOPPING_FIX_MERCHANT_CENTER_ACCOUNT_SUSPENSION_WARNING": "Fix a Merchant Center account warning",
    "SHOPPING_TARGET_ALL_OFFERS": "Target all products in Shopping",
}


# __OWNER__ never raises budgets — these are dropped entirely (moving unused budget between campaigns stays).
HIDDEN = {"CAMPAIGN_BUDGET", "FORECASTING_CAMPAIGN_BUDGET", "MARGINAL_ROI_CAMPAIGN_BUDGET"}


def _name(t: str) -> str:
    return PLAIN.get(t, t.replace("_", " ").capitalize())


def _impact(r) -> dict:
    b, p = r.recommendation.impact.base_metrics, r.recommendation.impact.potential_metrics
    d = {"clicks": round(p.clicks - b.clicks), "cost": round((p.cost_micros - b.cost_micros) / 1e6, 2),
         "sales": round(p.conversions - b.conversions, 1), "impressions": round(p.impressions - b.impressions)}
    return {k: v for k, v in d.items() if v}


def _impact_text(i: dict) -> str:
    parts = []
    if i.get("clicks"):
        parts.append(f"{i['clicks']:+,} clicks")
    if i.get("sales"):
        parts.append(f"{i['sales']:+g} sales")
    if i.get("cost"):
        parts.append(f"{'+' if i['cost'] > 0 else '-'}${abs(i['cost']):,.2f} cost")
    if not parts and i.get("impressions"):
        parts.append(f"{i['impressions']:+,} impressions")
    return ("Google's estimate per week: " + ", ".join(parts)) if parts else "Google gives no estimate for this one"


def _gerr(e) -> str:
    """Google's actual reason (GoogleAdsException hides it inside .failure)."""
    try:
        return "; ".join(f"{x.message} [{x.location.field_path_elements[0].field_name if x.location.field_path_elements else ''}]"
                         for x in e.failure.errors)[:300]
    except Exception:
        return f"{type(e).__name__}: {str(e)[:200]}"


def _impact_safe(r) -> dict:
    try:
        return _impact(r)
    except Exception:
        return {}


def for_account(account: str) -> dict:
    cid = aa.customer_id(account)
    try:
        camps = {r.campaign.resource_name: r.campaign.name for r in gi._rows(cid, "SELECT campaign.resource_name, campaign.name FROM campaign")}
    except Exception:
        camps = {}
    score = None
    try:
        for r in gi._rows(cid, "SELECT customer.optimization_score FROM customer LIMIT 1"):
            score = round(r.customer.optimization_score * 100, 1) if r.customer.optimization_score else None
    except Exception:
        pass
    q = ("SELECT recommendation.resource_name, recommendation.type, recommendation.campaign, "
         "recommendation.impact.base_metrics.clicks, recommendation.impact.base_metrics.cost_micros, "
         "recommendation.impact.base_metrics.conversions, recommendation.impact.base_metrics.impressions, "
         "recommendation.impact.potential_metrics.clicks, recommendation.impact.potential_metrics.cost_micros, "
         "recommendation.impact.potential_metrics.conversions, recommendation.impact.potential_metrics.impressions "
         "FROM recommendation WHERE recommendation.dismissed = FALSE")
    # Oct 22: Google only accepts the whole impact block (picking its sub-numbers gave "Unrecognized fields")
    q_whole = ("SELECT recommendation.resource_name, recommendation.type, recommendation.campaign, recommendation.impact "
               "FROM recommendation WHERE recommendation.dismissed = FALSE")
    recs = {}
    q_min = ("SELECT recommendation.resource_name, recommendation.type, recommendation.campaign FROM recommendation")
    errs, rows = [], None
    got_impact = False
    for attempt in (q_whole, q, q_min, "SELECT recommendation.resource_name, recommendation.type FROM recommendation"):
        try:
            rows = list(gi._rows(cid, attempt))
            got_impact = attempt in (q_whole, q)
            break
        except Exception as e:
            errs.append(_gerr(e))
    if rows is None:
        raise RuntimeError("Google rejected the recommendations request: " + " / ".join(errs))
    for r in rows:
        t = r.recommendation.type_.name if hasattr(r.recommendation, "type_") else str(r.recommendation.type)
        if t in HIDDEN:
            continue
        rec = {"type": t, "what": _name(t), "campaign": camps.get(getattr(r.recommendation, "campaign", ""), ""), "impact": _impact_safe(r) if got_impact else {}}
        rec["impact_text"] = _impact_text(rec["impact"]) if got_impact else "Google's estimate couldn't be loaded this time"
        recs[r.recommendation.resource_name] = rec
    # amounts Google suggests (budgets, keywords, bids) — optional detail; skipped quietly if a field isn't available
    detail_qs = [] and [  # Oct 22: budget-raise recommendations are hidden anyway, so this lookup was dropped
        ("SELECT recommendation.resource_name, recommendation.campaign_budget_recommendation.current_budget_amount_micros, "
         "recommendation.campaign_budget_recommendation.recommended_budget_amount_micros FROM recommendation "
         "WHERE recommendation.type = 'CAMPAIGN_BUDGET' AND recommendation.dismissed = FALSE", "budget"),
    ]
    for q2, kind in detail_qs:
        try:
            for r in gi._rows(cid, q2):
                rec = recs.get(r.recommendation.resource_name)
                if not rec:
                    continue
                if kind == "budget":
                    b = r.recommendation.campaign_budget_recommendation
                    if b.recommended_budget_amount_micros:
                        rec["amount"] = (f"Budget ${b.current_budget_amount_micros / 1e6:,.2f}/day → "
                                         f"${b.recommended_budget_amount_micros / 1e6:,.2f}/day")
                else:
                    k = r.recommendation.keyword_recommendation
                    rec["amount"] = f"Keyword “{k.keyword.text}”" + (f" at ${k.recommended_cpc_bid_micros / 1e6:,.2f} max CPC"
                                                                    if k.recommended_cpc_bid_micros else "")
        except Exception:
            pass
    items = sorted(recs.values(), key=lambda x: -(x["impact"].get("sales", 0) * 1000 + x["impact"].get("clicks", 0)))
    return {"business": aa.NAMES.get(account, account), "optimization_score": score, "count": len(items),
            "recommendations": items,
            "note": ("Budget-raise recommendations are hidden (__OWNER__ never raises budgets). Google's estimates, per week. Many recommendations mainly increase spend — judge each one by cost "
                     "per sale, not Google's score. Nothing is applied automatically.")}


def refresh() -> dict:
    out = {"updated": time.strftime("%Y-%m-%d %H:%M"), "accounts": {}}
    for acct in ("main", "brand"):
        try:
            out["accounts"][acct] = for_account(acct)
        except Exception as e:
            out["accounts"][acct] = {"business": aa.NAMES.get(acct, acct), "error": _gerr(e) if hasattr(e, "failure") else str(e)[:400]}
    CACHE.parent.mkdir(exist_ok=True)
    CACHE.write_text(json.dumps(out, indent=1))
    return out


def cached() -> dict:
    try:
        return json.loads(CACHE.read_text())
    except Exception:
        return {}

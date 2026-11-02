"""Google Ads client — build-spec Section 4.

Read/reporting only. There is deliberately no mutate_campaign() or similar
in this file: the spec says Jarvis should never call mutate endpoints
directly, only propose changes for approval. If that constraint ever
changes, it should be a new, explicitly-named, separately-reviewed function
— not a parameter on an existing reporting call.
"""
from __future__ import annotations

import os

from shared.clients import require_env

_DEV_TOKEN = os.environ.get("GOOGLE_ADS_DEVELOPER_TOKEN")
_CLIENT_ID = os.environ.get("GOOGLE_ADS_CLIENT_ID")
_CLIENT_SECRET = os.environ.get("GOOGLE_ADS_CLIENT_SECRET")
_REFRESH_TOKEN = os.environ.get("GOOGLE_ADS_REFRESH_TOKEN")
_LOGIN_CUSTOMER_ID = os.environ.get("GOOGLE_ADS_LOGIN_CUSTOMER_ID")


def _client():
    try:
        from google.ads.googleads.client import GoogleAdsClient
    except ImportError as e:
        raise RuntimeError("Google Ads support needs google-ads — see docs/credentials.md.") from e

    require_env(
        "Google Ads",
        GOOGLE_ADS_DEVELOPER_TOKEN=_DEV_TOKEN,
        GOOGLE_ADS_CLIENT_ID=_CLIENT_ID,
        GOOGLE_ADS_CLIENT_SECRET=_CLIENT_SECRET,
        GOOGLE_ADS_REFRESH_TOKEN=_REFRESH_TOKEN,
    )
    return GoogleAdsClient.load_from_dict({
        "developer_token": _DEV_TOKEN,
        "client_id": _CLIENT_ID,
        "client_secret": _CLIENT_SECRET,
        "refresh_token": _REFRESH_TOKEN,
        "login_customer_id": _LOGIN_CUSTOMER_ID,
        "use_proto_plus": True,
    })


_REPORT_QUERY = """
    SELECT campaign.name, metrics.cost_micros, metrics.conversions,
           metrics.ctr, metrics.average_cpc, segments.date
    FROM campaign
    WHERE segments.date DURING LAST_7_DAYS
"""


def pull_account_metrics(customer_id: str) -> dict:
    """Returns {spend, conversions, ctr, cpa, trend[]} shaped to match
    shared.models.AdsAccountMetrics, aggregated across campaigns for the
    account. trend is a daily spend series for the sparkline."""
    client = _client()
    ga_service = client.get_service("GoogleAdsService")

    by_day: dict[str, dict] = {}
    stream = ga_service.search_stream(customer_id=customer_id, query=_REPORT_QUERY)
    for batch in stream:
        for row in batch.results:
            day = row.segments.date
            d = by_day.setdefault(day, {"cost": 0.0, "conversions": 0.0, "clicks_ctr": [], "cpc": []})
            d["cost"] += row.metrics.cost_micros / 1_000_000
            d["conversions"] += row.metrics.conversions
            d["clicks_ctr"].append(row.metrics.ctr)
            d["cpc"].append(row.metrics.average_cpc / 1_000_000)

    days = sorted(by_day)
    spend = sum(d["cost"] for d in by_day.values())
    conversions = sum(d["conversions"] for d in by_day.values())
    ctr_values = [v for d in by_day.values() for v in d["clicks_ctr"]]
    cpc_values = [v for d in by_day.values() for v in d["cpc"]]
    return {
        "spend": round(spend, 2),
        "conversions": round(conversions, 1),
        "ctr": round(sum(ctr_values) / len(ctr_values), 4) if ctr_values else 0.0,
        "cpa": round(spend / conversions, 2) if conversions else 0.0,
        "trend": [round(by_day[d]["cost"], 2) for d in days],
    }


def find_optimization_suggestions(customer_id: str, cpa_drift_threshold: float = 0.20) -> list[dict]:
    """Pure analysis over pulled reporting data — no mutate call. Returns
    proposals shaped for PendingApproval.payload, e.g.:
    {"action": "pause_keyword", "campaign": "...", "keyword": "...", "reason": "..."}
    This is intentionally simple (week-over-week CPA drift) — a real
    implementation should compare against your own historical baselines,
    not just this file's heuristic.
    """
    current = pull_account_metrics(customer_id)
    if len(current["trend"]) < 2:
        return []
    recent_avg = sum(current["trend"][-3:]) / min(3, len(current["trend"]))
    baseline_avg = sum(current["trend"][:-3]) / max(1, len(current["trend"]) - 3)
    if baseline_avg <= 0:
        return []
    drift = (recent_avg - baseline_avg) / baseline_avg
    if drift < cpa_drift_threshold:
        return []
    return [{
        "action": "review_spend_pacing",
        "customer_id": customer_id,
        "reason": f"Spend pacing up {drift:.0%} over the trailing period — review budget pacing.",
        "current_cpa": current["cpa"],
    }]

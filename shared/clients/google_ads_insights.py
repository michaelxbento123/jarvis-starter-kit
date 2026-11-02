"""Google Ads deep read access for the Ads Strategist — campaigns, keywords,
search terms, ads + policy status, and a guarded read-only GAQL query.
Read-only: every call here is a SELECT through GoogleAdsService.search.
(The one write the Ads Strategist may make — fixing policy-flagged ad text —
lives separately in google_ads_policy.py.)
"""
from __future__ import annotations

from datetime import date, timedelta

from shared.clients.google_ads import _client


def _range(days: int, offset: int = 0) -> tuple[str, str]:
    end = date.today() - timedelta(days=1 + offset)        # through yesterday
    start = end - timedelta(days=days - 1)
    return start.isoformat(), end.isoformat()


def _rows(customer_id: str, query: str):
    svc = _client().get_service("GoogleAdsService")
    for batch in svc.search_stream(customer_id=customer_id, query=query):
        yield from batch.results


def _money(micros) -> float:
    return round((micros or 0) / 1_000_000, 2)


def _ratio(a, b, nd=2):
    return round(a / b, nd) if b else None


def account_name(customer_id: str) -> str | None:
    for r in _rows(customer_id, "SELECT customer.descriptive_name, customer.currency_code FROM customer LIMIT 1"):
        return r.customer.descriptive_name
    return None


_CAMPAIGN_Q = """
SELECT campaign.id, campaign.name, campaign.status, campaign.advertising_channel_type,
       campaign.bidding_strategy_type, campaign_budget.amount_micros,
       metrics.cost_micros, metrics.impressions, metrics.clicks, metrics.conversions,
       metrics.conversions_value, metrics.search_impression_share,
       metrics.search_budget_lost_impression_share, metrics.search_rank_lost_impression_share
FROM campaign
WHERE segments.date BETWEEN '{s}' AND '{e}' AND campaign.status != 'REMOVED'
"""


def _campaign_totals(customer_id: str, s: str, e: str) -> dict:
    out = {}
    for r in _rows(customer_id, _CAMPAIGN_Q.format(s=s, e=e)):
        c = out.setdefault(r.campaign.id, {
            "campaign": r.campaign.name, "status": r.campaign.status.name,
            "type": r.campaign.advertising_channel_type.name,
            "bidding": r.campaign.bidding_strategy_type.name,
            "daily_budget": _money(r.campaign_budget.amount_micros),
            "cost": 0.0, "impressions": 0, "clicks": 0, "conversions": 0.0, "conv_value": 0.0,
            "search_impression_share": None, "lost_is_budget": None, "lost_is_rank": None})
        c["cost"] += _money(r.metrics.cost_micros)
        c["impressions"] += r.metrics.impressions
        c["clicks"] += r.metrics.clicks
        c["conversions"] += r.metrics.conversions
        c["conv_value"] += r.metrics.conversions_value
        if r.metrics.search_impression_share:
            c["search_impression_share"] = round(r.metrics.search_impression_share, 3)
            c["lost_is_budget"] = round(r.metrics.search_budget_lost_impression_share, 3)
            c["lost_is_rank"] = round(r.metrics.search_rank_lost_impression_share, 3)
    for c in out.values():
        c["cost"] = round(c["cost"], 2)
        c["conversions"] = round(c["conversions"], 1)
        c["conv_value"] = round(c["conv_value"], 2)
        c["roas"] = _ratio(c["conv_value"], c["cost"])
        c["cpa"] = _ratio(c["cost"], c["conversions"])
        c["ctr_pct"] = _ratio(c["clicks"] * 100, c["impressions"])
        c["conv_rate_pct"] = _ratio(c["conversions"] * 100, c["clicks"])
    return out


def campaign_report(customer_id: str, days: int = 30) -> dict:
    s, e = _range(days)
    ps, pe = _range(days, offset=days)
    cur, prev = _campaign_totals(customer_id, s, e), _campaign_totals(customer_id, ps, pe)

    def tot(d):
        cost = sum(c["cost"] for c in d.values())
        conv = sum(c["conversions"] for c in d.values())
        val = sum(c["conv_value"] for c in d.values())
        clicks = sum(c["clicks"] for c in d.values())
        return {"cost": round(cost, 2), "conversions": round(conv, 1), "conv_value": round(val, 2),
                "clicks": clicks, "roas": _ratio(val, cost), "cpa": _ratio(cost, conv)}

    campaigns = []
    for cid, c in sorted(cur.items(), key=lambda kv: -kv[1]["cost"]):
        p = prev.get(cid)
        if p:
            c["prev_period"] = {k: p[k] for k in ("cost", "conversions", "conv_value", "roas", "cpa")}
        campaigns.append(c)
    return {"account": account_name(customer_id), "period": f"{s} to {e}",
            "previous_period": f"{ps} to {pe}", "totals": tot(cur), "previous_totals": tot(prev),
            "campaigns": campaigns}


def search_terms(customer_id: str, days: int = 30, limit: int = 40) -> dict:
    s, e = _range(days)
    q = f"""
    SELECT search_term_view.search_term, campaign.name, ad_group.name,
           metrics.cost_micros, metrics.clicks, metrics.impressions,
           metrics.conversions, metrics.conversions_value
    FROM search_term_view
    WHERE segments.date BETWEEN '{s}' AND '{e}'
    ORDER BY metrics.cost_micros DESC LIMIT {int(limit)}"""
    rows = []
    for r in _rows(customer_id, q):
        cost = _money(r.metrics.cost_micros)
        rows.append({"term": r.search_term_view.search_term, "campaign": r.campaign.name,
                     "ad_group": r.ad_group.name, "cost": cost, "clicks": r.metrics.clicks,
                     "conversions": round(r.metrics.conversions, 1),
                     "conv_value": round(r.metrics.conversions_value, 2),
                     "roas": _ratio(r.metrics.conversions_value, cost)})
    wasted = [r for r in rows if r["conversions"] == 0]
    return {"account": account_name(customer_id), "period": f"{s} to {e}",
            "top_terms_by_cost": rows,
            "zero_conversion_spend": round(sum(r["cost"] for r in wasted), 2),
            "zero_conversion_terms": len(wasted)}


def keywords(customer_id: str, days: int = 30, limit: int = 40) -> dict:
    s, e = _range(days)
    q = f"""
    SELECT ad_group_criterion.keyword.text, ad_group_criterion.keyword.match_type,
           ad_group_criterion.status, ad_group_criterion.quality_info.quality_score,
           campaign.name, ad_group.name, metrics.cost_micros, metrics.clicks,
           metrics.impressions, metrics.conversions, metrics.conversions_value
    FROM keyword_view
    WHERE segments.date BETWEEN '{s}' AND '{e}' AND ad_group_criterion.status != 'REMOVED'
    ORDER BY metrics.cost_micros DESC LIMIT {int(limit)}"""
    rows = []
    for r in _rows(customer_id, q):
        k = r.ad_group_criterion
        cost = _money(r.metrics.cost_micros)
        rows.append({"keyword": k.keyword.text, "match": k.keyword.match_type.name, "status": k.status.name,
                     "quality_score": k.quality_info.quality_score or None,
                     "campaign": r.campaign.name, "ad_group": r.ad_group.name, "cost": cost,
                     "clicks": r.metrics.clicks, "ctr_pct": _ratio(r.metrics.clicks * 100, r.metrics.impressions),
                     "conversions": round(r.metrics.conversions, 1), "roas": _ratio(r.metrics.conversions_value, cost)})
    return {"account": account_name(customer_id), "period": f"{s} to {e}", "keywords": rows}


def policy_issues(customer_id: str) -> dict:
    q = """
    SELECT ad_group_ad.ad.id, ad_group_ad.ad.type, ad_group_ad.ad.final_urls,
           ad_group_ad.ad.responsive_search_ad.headlines, ad_group_ad.ad.responsive_search_ad.descriptions,
           ad_group_ad.policy_summary.approval_status, ad_group_ad.policy_summary.review_status,
           ad_group_ad.policy_summary.policy_topic_entries, ad_group_ad.status,
           campaign.name, ad_group.name
    FROM ad_group_ad
    WHERE ad_group_ad.status != 'REMOVED'
      AND ad_group_ad.policy_summary.approval_status IN ('DISAPPROVED', 'APPROVED_LIMITED', 'AREA_OF_INTEREST_ONLY')"""
    ads = []
    for r in _rows(customer_id, q):
        aga = r.ad_group_ad
        topics = []
        for t in aga.policy_summary.policy_topic_entries:
            ev = []
            for e in t.evidences:
                ev += list(e.text_list.texts)
            topics.append({"topic": t.topic, "type": t.type_.name, "evidence": ev})
        rsa = aga.ad.responsive_search_ad
        ads.append({"ad_id": aga.ad.id, "ad_type": aga.ad.type_.name, "campaign": r.campaign.name,
                    "ad_group": r.ad_group.name, "approval": aga.policy_summary.approval_status.name,
                    "review": aga.policy_summary.review_status.name, "policy_topics": topics,
                    "final_urls": list(aga.ad.final_urls),
                    "headlines": [h.text for h in rsa.headlines], "descriptions": [d.text for d in rsa.descriptions]})
    return {"account": account_name(customer_id), "ads_with_policy_issues": ads}


_FORBIDDEN = ("mutate", "insert", "update", "delete", "remove", "create")


def run_query(customer_id: str, gaql: str, limit: int = 200) -> dict:
    q = gaql.strip().rstrip(";")
    if not q.upper().startswith("SELECT") or any(w in q.lower().split() for w in _FORBIDDEN):
        raise ValueError("Only read-only SELECT queries are allowed.")
    if " limit " not in q.lower():
        q += f" LIMIT {int(limit)}"
    from google.protobuf.json_format import MessageToDict
    rows = [MessageToDict(r._pb, preserving_proto_field_name=True) for r in _rows(customer_id, q)]
    return {"rows": rows[:limit], "count": len(rows)}

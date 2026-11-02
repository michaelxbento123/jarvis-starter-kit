"""Ads Strategist analysis, shared by the Hermes plugin (tools_ads_pro.py) and the
bridge (dashboard profit card). Read-only: everything is a Google Ads SELECT.

- profit_check (the scorecard): spend, sales, revenue, ROAS and cost per sale, all
  exactly as Google Ads reports them, vs the previous period; cached for the
  dashboard in data/ads_profit.json. No outside profit estimates.
- wasted_spend: search terms / keywords that spent money with zero sales.
- tracking_health: is Google recording sales correctly (so the profit numbers
  can be trusted)?
- segments: performance by device, location, hour, weekday or ad.
"""
from __future__ import annotations

import json
import os
import time
from datetime import date, timedelta
from pathlib import Path

from shared.clients import google_ads_insights as gi

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / "data" / "ads_profit.json"
from shared.kit import ADS_NAMES as NAMES   # the business names typed in setup


def customer_id(account: str) -> str:
    cid = os.environ.get(f"GOOGLE_ADS_CUSTOMER_ID_{account.upper()}", "").replace("-", "").strip()
    if not cid:
        raise ValueError(f"No GOOGLE_ADS_CUSTOMER_ID_{account.upper()} in .env")
    return cid


def _change(cur, prev):
    if cur is None or prev in (None, 0):
        return None
    return f"{(cur - prev) / prev * 100:+.0f}%"


# ---- the scorecard: Google Ads' own numbers -----------------------------------------------

def profit_check(account: str, days: int = 30) -> dict:
    rep = gi.campaign_report(customer_id(account), days)

    def score(t: dict) -> dict:
        return {"ad_spend": t["cost"], "sales": t["conversions"], "cost_per_sale": t["cpa"], "clicks": t.get("clicks"),
                "cpc": round(t["cost"] / t["clicks"], 2) if t.get("clicks") else None}

    cur, prev = score(rep["totals"]), score(rep["previous_totals"])
    cur["vs_previous"] = {k: _change(cur[k], prev[k]) for k in ("ad_spend", "sales", "cost_per_sale", "cpc")}
    camps = [{"campaign": c.get("campaign"), "status": c.get("status"), "ad_spend": c.get("cost"),
              "sales": c.get("conversions"), "cost_per_sale": c.get("cpa"), "clicks": c.get("clicks"),
              "previous": {k: (c.get("prev_period") or {}).get(k) for k in ("cost", "conversions", "cpa")}}
             for c in rep["campaigns"]]
    result = {"account": rep["account"] or NAMES.get(account), "period": rep["period"],
              "previous_period": rep["previous_period"], "days": days, "this_period": cur, "previous": prev,
              "campaigns": camps,
              "how_to_report": ("Use only spend, sales (conversions), cost per sale, clicks and CPC as Google Ads reports "
                                "them. Don't report revenue, ROAS or profit: the sale values recorded in these accounts "
                                "don't match real order values.")}
    _cache(account, result)
    return result


def _cache(account: str, r: dict) -> None:
    try:
        CACHE.parent.mkdir(exist_ok=True)
        data = json.loads(CACHE.read_text()) if CACHE.exists() else {}
        data[account] = {"checked": time.strftime("%Y-%m-%d %H:%M"), "business": NAMES.get(account, r["account"]),
                         "period": r["period"], "days": r["days"], **r["this_period"]}
        CACHE.write_text(json.dumps(data, indent=1))
    except Exception:
        pass


def cached_profit() -> dict:
    try:
        return json.loads(CACHE.read_text())
    except Exception:
        return {}


# ---- wasted spend ----------------------------------------------------------------------

def wasted_spend(account: str, days: int = 30) -> dict:
    cid = customer_id(account)
    # "Clear waste" = spent more than the account's own average cost per sale (Google's numbers) with
    # no sale, or 20+ clicks with no sale. Smaller amounts go on a watch list, not cut.
    tot = gi.campaign_report(cid, days)["totals"]
    floor = tot.get("cpa") or 30.0
    terms = gi.search_terms(cid, days, 300).get("top_terms_by_cost", [])
    kws = gi.keywords(cid, days, 300).get("keywords", [])
    zero_t = [t for t in terms if (t.get("conversions") or 0) == 0 and (t.get("cost") or 0) > 0]
    zero_k = [k for k in kws if (k.get("conversions") or 0) == 0 and (k.get("cost") or 0) > 0]

    def clear(x):
        return (x.get("cost") or 0) >= floor or (x.get("clicks") or 0) >= 20

    clear_t = sorted([t for t in zero_t if clear(t)], key=lambda t: -t["cost"])
    clear_k = sorted([k for k in zero_k if clear(k)], key=lambda k: -k["cost"])
    watch_t = sorted([t for t in zero_t if not clear(t)], key=lambda t: -t["cost"])[:15]
    s, e = gi._range(days)
    return {
        "account": NAMES.get(account), "period": f"{s} to {e}",
        "rule": f"Clear waste = spent ${floor:,.0f}+ (this account's average cost per sale) or 20+ clicks with zero sales.",
        "total_spend_on_zero_sale_search_terms": round(sum(t["cost"] for t in zero_t), 2),
        "clear_waste_search_terms": [{k: t.get(k) for k in ("term", "campaign", "ad_group", "cost", "clicks")} for t in clear_t[:30]],
        "clear_waste_keywords": [{k: x.get(k) for k in ("keyword", "match", "campaign", "ad_group", "cost", "clicks", "quality_score")} for x in clear_k[:20]],
        "watch_list": [{k: t.get(k) for k in ("term", "cost", "clicks")} for t in watch_t],
        "suggested_negative_keywords": [f"[{t['term']}]" for t in clear_t[:30]],
        "how_to_add_negatives": [
            "Google Ads → left menu Campaigns → Audiences, keywords and content → Search keywords.",
            "Click the 'Negative search keywords' tab, then the blue + button.",
            "Choose 'Add to campaign' and pick the campaign shown next to each term (or a shared negative list).",
            "Paste the terms one per line, keeping the [brackets] for exact match, then Save.",
            "For a wasted KEYWORD instead: Search keywords tab → tick it → Edit → Pause (recommendation only; __OWNER__ decides).",
        ],
    }


# ---- tracking health -----------------------------------------------------------------------

def _enum(x) -> str:
    return getattr(x, "name", str(x))


def tracking_health(account: str) -> dict:
    cid = customer_id(account)
    actions, problems, ok = [], [], []
    for r in gi._rows(cid, """
        SELECT conversion_action.id, conversion_action.name, conversion_action.status, conversion_action.category,
               conversion_action.type, conversion_action.primary_for_goal, conversion_action.counting_type,
               conversion_action.include_in_conversions_metric
        FROM conversion_action WHERE conversion_action.status != 'REMOVED'"""):
        ca = r.conversion_action
        actions.append({"name": ca.name, "status": _enum(ca.status), "category": _enum(ca.category),
                        "source": _enum(ca.type_), "primary": bool(ca.primary_for_goal),
                        "counted_in_conversions": bool(ca.include_in_conversions_metric),
                        "counting": _enum(ca.counting_type)})
    by_action = {}
    for r in gi._rows(cid, """
        SELECT segments.conversion_action_name, metrics.all_conversions, metrics.all_conversions_value
        FROM customer WHERE segments.date DURING LAST_30_DAYS"""):
        n = r.segments.conversion_action_name
        a = by_action.setdefault(n, {"conversions_30d": 0.0, "value_30d": 0.0})
        a["conversions_30d"] += r.metrics.all_conversions
        a["value_30d"] += r.metrics.all_conversions_value
    for a in actions:
        a.update({k: round(v, 2) for k, v in by_action.get(a["name"], {"conversions_30d": 0, "value_30d": 0}).items()})
    last_sale, clicks_since = None, 0
    daily = []
    for r in gi._rows(cid, """SELECT segments.date, metrics.clicks, metrics.conversions FROM customer
                              WHERE segments.date DURING LAST_30_DAYS"""):
        daily.append((r.segments.date, r.metrics.clicks, r.metrics.conversions))
    daily.sort()
    for d, c, conv in daily:
        if conv > 0:
            last_sale, clicks_since = d, 0
        else:
            clicks_since += c

    purchases = [a for a in actions if a["category"] == "PURCHASE" and a["status"] == "ENABLED"]
    counted_purchases = [a for a in purchases if a["counted_in_conversions"]]
    if not purchases:
        problems.append("No enabled PURCHASE conversion action — Google isn't set up to record sales, so 'conversions' may not be sales.")
    elif len(counted_purchases) > 1:
        problems.append(f"{len(counted_purchases)} purchase actions are all counted as conversions "
                        f"({', '.join(a['name'] for a in counted_purchases)}) — one sale may be counted twice, which would overstate profit.")
    else:
        ok.append(f"One purchase action counted as conversions: {counted_purchases[0]['name'] if counted_purchases else purchases[0]['name']}.")
    for a in counted_purchases:
        if a["counting"] != "MANY_PER_CLICK" and a["counting"] != "UNSPECIFIED":
            pass
        if a["conversions_30d"] > 0 and a["value_30d"] == 0:
            problems.append(f"'{a['name']}' records sales but no sale value — revenue/ROAS can't be trusted (profit ranges still work).")
    noisy = [a for a in actions if a["counted_in_conversions"] and a["category"] not in ("PURCHASE", "DEFAULT")]
    if noisy:
        problems.append("These non-purchase actions are counted as conversions, which inflates 'sales': "
                        + ", ".join(f"{a['name']} ({a['category'].lower()})" for a in noisy))
    if last_sale is None:
        problems.append("No recorded conversions at all in the last 30 days." + (" Clicks are still coming in — tracking may be broken." if sum(c for _, c, _ in daily) else ""))
    elif clicks_since >= 60:
        problems.append(f"Last recorded sale was {last_sale}, with {clicks_since} clicks since — check the tracking tag isn't broken.")
    else:
        ok.append(f"Most recent recorded sale: {last_sale}.")
    result = {"account": NAMES.get(account), "trustworthy": not problems, "problems": problems, "looks_fine": ok,
              "conversion_actions": actions}
    try:   # remembered for the dashboard
        p = ROOT / "data" / "ads_tracking.json"
        data = json.loads(p.read_text()) if p.exists() else {}
        data[account] = {"checked": time.strftime("%Y-%m-%d %H:%M"), "problems": problems}
        p.write_text(json.dumps(data, indent=1))
    except Exception:
        pass
    return result


# ---- segments ----------------------------------------------------------------------------

_SEG = {
    "device": ("segments.device", "campaign"),
    "hour": ("segments.hour", "campaign"),
    "weekday": ("segments.day_of_week", "campaign"),
    "location": ("campaign_criterion.criterion_id", None),   # handled separately below
    "ad": ("ad_group_ad.ad.id", "ad_group_ad"),
}


def segments(account: str, by: str, days: int = 30) -> dict:
    cid = customer_id(account)
    s, e = gi._range(days)
    rows = {}
    if by == "location":
        q = f"""SELECT geographic_view.country_criterion_id, segments.geo_target_region, metrics.cost_micros, metrics.clicks,
                       metrics.conversions, metrics.conversions_value FROM geographic_view WHERE segments.date BETWEEN '{s}' AND '{e}'"""
        key = lambda r: r.segments.geo_target_region or str(r.geographic_view.country_criterion_id)
    elif by == "ad":
        q = f"""SELECT ad_group_ad.ad.id, ad_group_ad.ad.responsive_search_ad.headlines, ad_group.name, metrics.cost_micros,
                       metrics.clicks, metrics.impressions, metrics.conversions, metrics.conversions_value FROM ad_group_ad
                WHERE segments.date BETWEEN '{s}' AND '{e}' AND ad_group_ad.status != 'REMOVED'"""
        key = lambda r: f"{r.ad_group.name} · ad {r.ad_group_ad.ad.id}: " + " | ".join(h.text for h in list(r.ad_group_ad.ad.responsive_search_ad.headlines)[:2])
    else:
        field = _SEG[by][0]
        q = f"""SELECT {field}, metrics.cost_micros, metrics.clicks, metrics.impressions, metrics.conversions,
                       metrics.conversions_value FROM campaign WHERE segments.date BETWEEN '{s}' AND '{e}'"""
        part = field.split(".")[1]
        key = lambda r: _enum(getattr(r.segments, part))
    for r in gi._rows(cid, q):
        k = key(r)
        d = rows.setdefault(k, {"segment": k, "cost": 0.0, "clicks": 0, "sales": 0.0, "revenue": 0.0})
        d["cost"] += gi._money(r.metrics.cost_micros)
        d["clicks"] += r.metrics.clicks
        d["sales"] += r.metrics.conversions
        d["revenue"] += r.metrics.conversions_value
    if by == "location" and rows:   # turn geoTargetConstants/123 into place names
        ids = [k for k in rows if str(k).startswith("geoTargetConstants/")]
        if ids:
            names = {}
            q2 = ("SELECT geo_target_constant.resource_name, geo_target_constant.name FROM geo_target_constant "
                  "WHERE geo_target_constant.resource_name IN (" + ", ".join(f"'{i}'" for i in ids[:200]) + ")")
            try:
                for r in gi._rows(cid, q2):
                    names[r.geo_target_constant.resource_name] = r.geo_target_constant.name
            except Exception:
                pass
            for k, d in rows.items():
                d["segment"] = names.get(k, k)
    out = []
    for d in rows.values():
        d["cost"], d["sales"] = round(d["cost"], 2), round(d["sales"], 1)
        d.pop("revenue", None)
        d["cost_per_sale"] = gi._ratio(d["cost"], d["sales"])
        d["cpc"] = gi._ratio(d["cost"], d["clicks"])
        out.append(d)
    out.sort(key=lambda d: -d["cost"])
    return {"account": NAMES.get(account), "by": by, "period": f"{s} to {e}", "rows": out[:40],
            "note": "Small segments (under ~30 clicks or 3 sales) aren't enough to act on."}


# ---- day-by-day numbers for the dashboard ------------------------------------------------
DAILY = ROOT / "data" / "ads_daily.json"


def daily(account: str, days: int = 7) -> list[dict]:
    """Cost, sales, revenue, profit (revenue minus ad cost, Google's numbers) and average CPC
    for each of the last `days` days INCLUDING today so far (newest first)."""
    cid = customer_id(account)
    end = date.today()
    start = end - timedelta(days=days - 1)
    rows = {}
    for r in gi._rows(cid, f"""SELECT segments.date, metrics.cost_micros, metrics.clicks, metrics.conversions,
                                      metrics.conversions_value FROM customer
                               WHERE segments.date BETWEEN '{start.isoformat()}' AND '{end.isoformat()}'"""):
        d = rows.setdefault(r.segments.date, {"date": r.segments.date, "cost": 0.0, "clicks": 0, "sales": 0.0, "revenue": 0.0})
        d["cost"] += gi._money(r.metrics.cost_micros)
        d["clicks"] += r.metrics.clicks
        d["sales"] += r.metrics.conversions
        d["revenue"] += r.metrics.conversions_value
    out = []
    for i in range(days):
        day = (end - timedelta(days=i)).isoformat()
        d = rows.get(day, {"date": day, "cost": 0.0, "clicks": 0, "sales": 0.0, "revenue": 0.0})
        out.append({"date": day, "cost": round(d["cost"], 2), "sales": round(d["sales"], 2),
                    "clicks": d["clicks"], "cpc": round(d["cost"] / d["clicks"], 2) if d["clicks"] else None})
    return out


def month_to_date(account: str) -> dict:
    """This month so far (1st through today): cost, sales, revenue, profit (revenue minus ad cost) and CPC."""
    cid = customer_id(account)
    end = date.today()
    start = end.replace(day=1)
    t = {"cost": 0.0, "clicks": 0, "sales": 0.0, "revenue": 0.0, "sales_by_conv_time": 0.0, "all_conv": 0.0}
    for r in gi._rows(cid, f"""SELECT metrics.cost_micros, metrics.clicks, metrics.conversions, metrics.conversions_value,
                                      metrics.conversions_by_conversion_date, metrics.all_conversions
                               FROM customer WHERE segments.date BETWEEN '{start.isoformat()}' AND '{end.isoformat()}'"""):
        t["cost"] += gi._money(r.metrics.cost_micros)
        t["clicks"] += r.metrics.clicks
        t["sales"] += r.metrics.conversions
        t["revenue"] += r.metrics.conversions_value
        t["sales_by_conv_time"] += r.metrics.conversions_by_conversion_date
        t["all_conv"] += r.metrics.all_conversions
    camp_sales = 0.0   # cross-check: campaign-level total should equal the account total
    for r in gi._rows(cid, f"""SELECT campaign.id, metrics.conversions FROM campaign
                               WHERE segments.date BETWEEN '{start.isoformat()}' AND '{end.isoformat()}'"""):
        camp_sales += r.metrics.conversions
    return {"from": start.isoformat(), "to": end.isoformat(), "cost": round(t["cost"], 2), "sales": round(t["sales"], 2),
            "clicks": t["clicks"], "cpc": round(t["cost"] / t["clicks"], 2) if t["clicks"] else None,
            "cost_per_sale": round(t["cost"] / t["sales"], 2) if t["sales"] else None,
            "check": {"sales_by_conversion_time": round(t["sales_by_conv_time"], 2), "all_conversions": round(t["all_conv"], 2),
                      "campaign_level_sales": round(camp_sales, 2), "revenue_google_tracked": round(t["revenue"], 2),
                      "pulled_at": time.strftime("%H:%M:%S")}}


def refresh_daily(days: int = 7) -> dict:
    data = {"updated": time.strftime("%Y-%m-%d %H:%M"), "accounts": {}}
    for acct in ("main", "brand"):
        try:
            data["accounts"][acct] = {"business": NAMES[acct], "days": daily(acct, days), "month": month_to_date(acct)}
        except Exception as e:
            data["accounts"][acct] = {"business": NAMES[acct], "error": str(e)[:200], "days": []}
    try:
        DAILY.parent.mkdir(exist_ok=True)
        DAILY.write_text(json.dumps(data, indent=1))
    except Exception:
        pass
    return data


def cached_daily() -> dict:
    try:
        return json.loads(DAILY.read_text())
    except Exception:
        return {}


# ---- weekly numbers for the Documenter's scorecard (last 8 full/partial weeks, Mon–Sun) ----

WEEKLY = ROOT / "data" / "ads_weekly.json"


def weekly(account: str, weeks: int = 8) -> list[dict]:
    today = date.today()
    start = today - timedelta(days=today.weekday()) - timedelta(weeks=weeks - 1)
    q = ("SELECT segments.week, metrics.cost_micros, metrics.conversions, metrics.clicks FROM customer "
         f"WHERE segments.date BETWEEN '{start.isoformat()}' AND '{today.isoformat()}'")
    rows = {}
    for r in gi._rows(customer_id(account), q):
        w = r.segments.week
        d = rows.setdefault(w, {"week": w, "cost": 0.0, "sales": 0.0, "clicks": 0})
        d["cost"] += r.metrics.cost_micros / 1e6
        d["sales"] += r.metrics.conversions
        d["clicks"] += r.metrics.clicks
    out = []
    for w in sorted(rows):
        d = rows[w]
        out.append({"week": w, "cost": round(d["cost"], 2), "sales": round(d["sales"], 1), "clicks": d["clicks"],
                    "cost_per_sale": round(d["cost"] / d["sales"], 2) if d["sales"] else None})
    return out


def refresh_weekly() -> dict:
    out = {"updated": time.strftime("%Y-%m-%d %H:%M"), "accounts": {}}
    for acct in ("main", "brand"):
        try:
            out["accounts"][acct] = {"business": NAMES.get(acct, acct), "weeks": weekly(acct)}
        except Exception as e:
            out["accounts"][acct] = {"business": NAMES.get(acct, acct), "error": f"{type(e).__name__}: {str(e)[:200]}"}
    WEEKLY.write_text(json.dumps(out, indent=1))
    return out

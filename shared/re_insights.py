"""Real Estate Analyst: deal math, lead ranking, "is it listed for sale?" checks and follow-up
reminders — all READ-ONLY on the Lead Tracker (results live in data/re_insights.json for the dashboard).

- Deal analysis: the same math as the tracker's formula columns (EGI, NOI, cap rate, down payment,
  loan, debt service, cash flow, cash-on-cash, DSCR), computed in Python so it's right even before
  Excel recalculates. Leads missing inputs are flagged with exactly what's missing — never estimated.
- Ranking: 0-100 score from __OWNER__'s mentor's rules (county/area, property type, flood zone X,
  structure, owner type, tenure, free & clear, contact info, deal numbers) with the reasons shown.
- MLS check: a web search (DuckDuckGo) for the address on Zillow, Realtor.com, Redfin, LoopNet and
  Crexi. "Possibly listed" comes with the link; "no listing found" is a search result, not a guarantee.
- Follow-ups: built but OFF until __OWNER__ starts outreach (JARVIS_RE_FOLLOWUPS=on in .env).
"""
from __future__ import annotations

import html
import json
import os
import re
import time
import urllib.parse
from datetime import date, datetime
from pathlib import Path

from shared import leads_book as lb

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "re_insights.json"
MLS = ROOT / "data" / "mls_checks.json"
FLOOD = ROOT / "data" / "flood_checks.json"

COUNTY_PTS = __import__("shared.kit", fromlist=["x"]).county_points()   # from setup
OCALA_CORE = re.compile(r"\bocala\b", re.I)
TYPE_PTS = {"mobile home park": 20, "rv park": 20, "apartment": 15}
INPUTS_FOR_ANALYSIS = ["asking_price", "gross_scheduled_income", "operating_expenses"]
INPUTS_FOR_FINANCING = ["down_payment_pct", "interest_rate", "amortization_years"]
NICE = {"asking_price": "asking price", "gross_scheduled_income": "yearly rent (gross scheduled income)",
        "operating_expenses": "operating expenses", "down_payment_pct": "down payment %", "interest_rate": "interest rate",
        "amortization_years": "loan term (years)", "units": "number of units"}
LISTING_SITES = ("zillow.com", "realtor.com", "redfin.com", "loopnet.com", "crexi.com", "homes.com", "trulia.com")


def _num(v):
    try:
        if v is None or (isinstance(v, str) and (not v.strip() or v.startswith("="))):
            return None
        return float(str(v).replace("$", "").replace(",", "").replace("%", ""))
    except ValueError:
        return None


def _pct(v):
    n = _num(v)
    if n is None:
        return None
    return n / 100 if n > 1 else n


def deal_metrics(lead: dict) -> dict:
    """Exactly the tracker's formulas. Returns numbers that can be computed + what's missing."""
    p = _num(lead.get("asking_price"))
    gsi = _num(lead.get("gross_scheduled_income"))
    vac = _num(lead.get("vacancy_credit_loss")) or 0
    oth = _num(lead.get("other_income")) or 0
    opex = _num(lead.get("operating_expenses"))
    dp = _pct(lead.get("down_payment_pct"))
    rate = _pct(lead.get("interest_rate"))
    yrs = _num(lead.get("amortization_years"))
    m: dict = {}
    if gsi is not None:
        m["effective_gross_income"] = gsi - vac + oth
        if opex is not None:
            m["noi"] = m["effective_gross_income"] - opex
            if p:
                m["cap_rate"] = m["noi"] / p
    if p and dp is not None:
        m["down_payment_dollars"] = p * dp
        m["loan_amount"] = p - m["down_payment_dollars"]
        m["total_cash_invested"] = m["down_payment_dollars"] + sum(_num(lead.get(k)) or 0 for k in ("closing_costs", "immediate_repairs", "initial_reserves"))
        if rate is not None and yrs:
            r, n = rate / 12, yrs * 12
            pmt = m["loan_amount"] * r / (1 - (1 + r) ** -n) if r else m["loan_amount"] / n
            m["annual_debt_service"] = pmt * 12
            if "noi" in m:
                m["annual_cash_flow"] = m["noi"] - m["annual_debt_service"]
                if m["total_cash_invested"]:
                    m["cash_on_cash"] = m["annual_cash_flow"] / m["total_cash_invested"]
                if m["annual_debt_service"]:
                    m["dscr"] = m["noi"] / m["annual_debt_service"]
    missing = [NICE[k] for k in INPUTS_FOR_ANALYSIS if _num(lead.get(k)) is None]
    fin_missing = [NICE[k] for k in INPUTS_FOR_FINANCING if lead.get(k) in (None, "")]
    out = {k: round(v, 4 if k in ("cap_rate", "cash_on_cash", "dscr") else 0) for k, v in m.items()}
    text = []
    if "cap_rate" in out:
        text.append(f"cap rate {out['cap_rate'] * 100:.1f}%")
    if "noi" in out:
        text.append(f"NOI ${out['noi']:,.0f}")
    if "cash_on_cash" in out:
        text.append(f"cash-on-cash {out['cash_on_cash'] * 100:.1f}%")
    if "dscr" in out:
        text.append(f"DSCR {out['dscr']:.2f}")
    return {"metrics": out, "summary": ", ".join(text), "missing": missing,
            "financing_missing": fin_missing if not missing else []}


def _county(lead: dict) -> str:
    cc = str(lead.get("city_county", "")).lower()
    for c in COUNTY_PTS:
        if c in cc:
            return c
    return ""


def _flood_cache() -> dict:
    try:
        return json.loads(FLOOD.read_text())
    except Exception:
        return {}


def _key(lead: dict) -> str:
    return f"{lead.get('property')}|{lead.get('city_county')}".lower()


def _flood(lead: dict, cache: dict | None = None) -> str:
    c = (cache if cache is not None else _flood_cache()).get(_key(lead))
    if c and c.get("zone"):
        return c["zone"].upper()
    n = str(lead.get("notes", ""))
    m = re.search(r"flood zone[:\s]*([A-Z]{1,2}\d*)\b", n, re.I)
    if "NOT YET CHECKED" in n.upper():
        return "unchecked"
    return m.group(1).upper() if m else "unchecked"


def score(lead: dict, deal: dict, mls: dict | None, flood_cache: dict | None = None) -> tuple[int, list[str], bool]:
    """0-100 + reasons. Returns excluded=True for leads that break a hard rule."""
    pts, why, out = 0, [], False
    status = str(lead.get("status", "")).lower()
    if status in ("dead", "closed"):
        return 0, [f"status {lead.get('status')}"], True
    c = _county(lead)
    if c:
        p = COUNTY_PTS[c]
        pts += p
        why.append(f"{c.title()} County")
    ptype = str(lead.get("property_type", "")).lower()
    notes = str(lead.get("notes", "")).lower()
    units = _num(lead.get("units"))
    if "rv park" in notes or "rv park" in ptype:
        pts += 20; why.append("RV park")
    elif ptype in TYPE_PTS:
        tp = TYPE_PTS[ptype]
        if ptype == "apartment" and units is not None:
            if units == 5 or 10 <= units <= 20:
                tp = 20; why.append(f"{int(units)}-unit apartment (target size)")
            else:
                tp = 5; why.append(f"{int(units)}-unit apartment (outside 5 or 10-20)")
        else:
            why.append(lead.get("property_type"))
        pts += tp
    fz = _flood(lead, flood_cache)
    if fz == "X":
        pts += 15; why.append("flood zone X (FEMA)")
    elif fz == "unchecked":
        why.append("flood zone not checked yet")
    else:
        return 0, [f"flood zone {fz} (rule: X only)"], True
    if re.search(r"built:? \d{4}|structure (confirmed|verified)", notes):
        pts += 5; why.append("has a building on record")
    owner = str(lead.get("owner_name", ""))
    if re.search(r"\b(LLC|L\.L\.C|INC|CORP|TRUST|TR|LP|LTD|PARTNERS|HOLDINGS|PROPERTIES)\b", owner, re.I):
        pts += 8; why.append("business/trust owner")
    yrs = _num(lead.get("years_owned"))
    if yrs and yrs >= 10:
        pts += 7; why.append(f"owned {int(yrs)} yrs")
    if str(lead.get("mortgage_status", "")).lower().startswith("free"):
        pts += 5; why.append("free & clear")
    if lead.get("owner_phone") or lead.get("owner_email"):
        pts += 5; why.append("contact info on file")
    m = deal.get("metrics", {})
    if m.get("cap_rate") is not None:
        if m["cap_rate"] >= 0.08:
            pts += 5; why.append(f"cap rate {m['cap_rate'] * 100:.1f}%")
        elif m["cap_rate"] < 0.05:
            pts -= 5; why.append(f"low cap rate {m['cap_rate'] * 100:.1f}%")
    if m.get("dscr") is not None and m["dscr"] >= 1.25:
        pts += 3; why.append(f"DSCR {m['dscr']:.2f}")
    if mls and mls.get("status") == "possibly listed":
        pts -= 30; why.append("possibly listed for sale — check")
    return max(0, min(100, pts)), why, out


# ---- "is it listed for sale?" -----------------------------------------------

def mls_check(address: str, city: str) -> dict:
    """Web search for an active listing of this address. Polite: one request, browser-like headers."""
    import httpx
    q = f"\"{address}\" {city} FL for sale"
    try:
        r = httpx.post("https://html.duckduckgo.com/html/", data={"q": q}, timeout=20, follow_redirects=True,
                       headers={"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/605.1.15 "
                                              "(KHTML, like Gecko) Version/17.0 Safari/605.1.15"})
    except Exception as e:
        return {"status": "couldn't check", "why": f"{type(e).__name__}"[:80], "checked": time.strftime("%Y-%m-%d")}
    if r.status_code == 202 or (r.status_code == 200 and "anomaly" in r.text.lower()):
        return {"status": "couldn't check", "why": "search is rate-limiting (202)", "checked": time.strftime("%Y-%m-%d")}
    if r.status_code != 200 or "result__a" not in r.text:
        return {"status": "couldn't check", "why": f"search answered {r.status_code}", "checked": time.strftime("%Y-%m-%d")}
    hits = []
    num = re.match(r"\s*(\d+)", address or "")
    street_words = [w for w in re.findall(r"[a-z]+", (address or "").lower()) if len(w) > 2][:2]
    for m in re.finditer(r'<a[^>]+class="result__a"[^>]+href="([^"]+)"[^>]*>(.*?)</a>.*?class="result__snippet"[^>]*>(.*?)</a>',
                         r.text, re.S):
        href = html.unescape(m.group(1))
        if "uddg=" in href:
            href = urllib.parse.unquote(href.split("uddg=")[1].split("&")[0])
        title = re.sub(r"<[^>]+>", "", html.unescape(m.group(2)))
        snip = re.sub(r"<[^>]+>", "", html.unescape(m.group(3)))
        site = next((s for s in LISTING_SITES if s in href), None)
        if not site:
            continue
        text = f"{title} {snip}".lower()
        same_place = (not num or num.group(1) in text) and all(w in text or w in href.lower() for w in street_words)
        if not same_place:
            continue
        # Public-record pages exist for EVERY property (Trulia/Zillow "home" pages with estimates, LoopNet
        # "/property/" record pages) — those are not listings. Only count real for-sale wording, and on LoopNet
        # / Crexi only actual listing pages.
        if site == "loopnet.com" and "/listing/" not in href.lower():
            continue
        if site == "crexi.com" and "/properties/" not in href.lower():
            continue
        sold = re.search(r"\b(sold|off market|off-market|not for sale|not currently listed|recently sold|pending|"
                         r"est\.? value|estimate|zestimate|property record|tax history)\b", text)
        active = re.search(r"\b(for sale|new listing|listed for|listing price|asking price|price reduced)\b", text)
        hits.append({"site": site, "url": href, "title": title[:120], "active": bool(active and not sold)})
    live = [h for h in hits if h["active"]]
    if live:
        return {"status": "possibly listed", "link": live[0]["url"], "site": live[0]["site"], "title": live[0]["title"],
                "checked": time.strftime("%Y-%m-%d")}
    return {"status": "no listing found", "pages_seen": len(hits), "checked": time.strftime("%Y-%m-%d")}


def _mls_cache() -> dict:
    try:
        return json.loads(MLS.read_text())
    except Exception:
        return {}


def check_listings(max_checks: int = 15, recheck_days: int = 30) -> dict:
    """Check the leads not checked in the last `recheck_days` (best-ranked first), a few per run."""
    cache = _mls_cache()
    leads = lb.read(limit=1000)["leads"]
    prev = _load_out()
    order = {x["row"]: i for i, x in enumerate(prev.get("ranked", []))}
    leads.sort(key=lambda l: order.get(l["row"], 9999))
    done = 0
    for l in leads:
        if done >= max_checks:
            break
        if str(l.get("status", "")).lower() in ("dead", "closed"):
            continue
        key = f"{l.get('property')}|{l.get('city_county')}".lower()
        c = cache.get(key)
        if c and (date.today() - date.fromisoformat(c["checked"])).days < recheck_days and c["status"] != "couldn't check":
            continue
        city = str(l.get("city_county", "")).split(",")[0].strip()
        cache[key] = mls_check(re.sub(r"\s+(ALL UNITS|APT|UNIT|LOT)\b.*$", "", str(l.get("property", "")), flags=re.I), city)
        done += 1
        if cache[key]["status"] == "couldn't check" and re.search(r"202|403|rate", cache[key].get("why", "")):
            break          # search is throttling — stop for today, try again tomorrow
        time.sleep(8)
    MLS.parent.mkdir(exist_ok=True)
    MLS.write_text(json.dumps(cache, indent=1))
    return {"checked_now": done, "possibly_listed": sum(1 for v in cache.values() if v["status"] == "possibly listed")}


def check_flood_zones(max_checks: int = 25) -> dict:
    """FEMA flood zone for tracker leads that haven't been checked (Census geocoder -> FEMA flood map)."""
    from shared import property_scan as ps
    cache = _flood_cache()
    done, found = 0, {}
    with ps._client() as c:
        for l in lb.read(limit=1000)["leads"]:
            if done >= max_checks:
                break
            k = _key(l)
            if (cache.get(k) or {}).get("zone") or "SAMPLE" in str(l.get("owner_name", "")).upper():
                continue
            addr = re.sub(r"\s+(APT|UNIT|LOT|STE|#)\s*\S+$", "", str(l.get("property", "")).strip(), flags=re.I)
            city = str(l.get("city_county", "")).split(",")[0].strip()
            try:
                zone, sub = ps._flood_zone(c, addr, city, "")
                cache[k] = {"zone": zone, "detail": sub, "checked": time.strftime("%Y-%m-%d")}
            except Exception as e:
                cache[k] = {"zone": None, "detail": f"check failed: {type(e).__name__}", "checked": time.strftime("%Y-%m-%d")}
            done += 1
            found[l.get("property")] = cache[k]["zone"] or cache[k]["detail"]
            time.sleep(0.5)
    FLOOD.parent.mkdir(exist_ok=True)
    FLOOD.write_text(json.dumps(cache, indent=1))
    return {"checked_now": done, "results": found}


# ---- the whole picture -------------------------------------------------------

def _load_out() -> dict:
    try:
        return json.loads(OUT.read_text())
    except Exception:
        return {}


def followups_on() -> bool:
    return os.environ.get("JARVIS_RE_FOLLOWUPS", "off").lower() in ("on", "true", "1", "yes")


def analyze() -> dict:
    data = lb.read(limit=1000)
    cache = _mls_cache()
    fcache = _flood_cache()
    ranked, excluded, need_info, listed, follow = [], [], [], [], []
    today = date.today()
    for l in data["leads"]:
        if "SAMPLE" in str(l.get("owner_name", "")).upper() and "555-123" in str(l.get("owner_phone", "")):
            continue          # the example row at the top of the tracker
        deal = deal_metrics(l)
        mls = cache.get(f"{l.get('property')}|{l.get('city_county')}".lower())
        s, why, out = score(l, deal, mls, fcache)
        rec = {"row": l["row"], "property": l.get("property"), "city_county": l.get("city_county"),
               "type": l.get("property_type"), "units": l.get("units"), "owner": l.get("owner_name"),
               "status": l.get("status"), "score": s, "why": why, "deal": deal["summary"],
               "missing": deal["missing"], "financing_missing": deal["financing_missing"],
               "mls": (mls or {}).get("status", "not checked yet"), "mls_link": (mls or {}).get("link")}
        if out:
            excluded.append(rec)
            continue
        ranked.append(rec)
        if deal["missing"]:
            need_info.append(rec)
        if rec["mls"] == "possibly listed":
            listed.append(rec)
        if followups_on() and str(l.get("status", "")).lower() in ("contacted", "negotiating"):
            dc = l.get("date_contacted")
            try:
                d = dc.date() if isinstance(dc, datetime) else date.fromisoformat(str(dc)[:10])
                waited = (today - d).days
            except Exception:
                waited = None
            if waited is None or waited >= int(os.environ.get("JARVIS_RE_FOLLOWUP_DAYS", "7")):
                follow.append({**rec, "days_since_contact": waited})
    ranked.sort(key=lambda r: -r["score"])
    out = {"updated": time.strftime("%Y-%m-%d %H:%M"), "total_leads": len(ranked) + len(excluded),
           "top10": ranked[:10], "ranked": ranked, "excluded": excluded[:50],
           "need_deal_info": len(need_info), "possibly_listed": listed,
           "followups_enabled": followups_on(), "followups": follow,
           "mls_checked": sum(1 for r in ranked if r["mls"] != "not checked yet"),
           "flood_checked": sum(1 for l in data["leads"] if (fcache.get(_key(l)) or {}).get("zone"))}
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(out, indent=1, default=str))
    return out


def cached() -> dict:
    return _load_out()

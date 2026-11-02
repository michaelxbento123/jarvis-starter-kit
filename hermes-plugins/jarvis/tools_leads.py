"""Real Estate Analyst tools for __OWNER__'s off-market income-property hunt:
screening his the Lead Tracker Excel tracker against his standing criteria, and a
guarded owner lookup (skip trace) it may run on its own — max 3/day, only for
properties that pass every rule.

Standing criteria (from __OWNER__, his mentor and his buyer friend):
- Counties: the ones typed in setup, in priority order (the first two are top priority).
- Types: mobile home parks, RV parks (marketed like MHPs), 5-plexes, and
  10-20 unit apartment buildings.
- Flood Zone X only; every other zone is out.
- Must have an existing building/structure.
- Numbers: cap rate 8%+, DSCR 1.25+, cash-on-cash 8%+.
- Never guess mortgage status; match ambiguous owners by parcel ID.
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

from shared.clients import NotConfigured
from shared.clients.skiptrace import skip_trace_owner

from .tools_uploads import _find

_ROOT = Path(__file__).resolve().parents[2]
SKIP_LOG = _ROOT / "logs" / "skiptrace.jsonl"
MAX_LOOKUPS_PER_DAY = 3

COUNTY_RANK = __import__("shared.kit", fromlist=["x"]).county_rank()   # from setup
TYPE_PATTERNS = [
    ("mobile home park", r"mobile\s*home\s*park|\bmhp\b|manufactured\s*home\s*(park|comm)|trailer\s*park|mobile\s*home\s*comm"),
    ("rv park", r"\brv\b|recreational\s*vehicle|campground"),
    ("5-plex", r"\b5[\s-]*plex|five[\s-]*plex|\b5\s*units?\b|quintuplex"),
]
APARTMENT = r"apartment|multi[\s-]*family|multifamily|\bmfr\b|\bunits?\b"
COLS = {
    "address": ["property address", "site address", "situs", "address", "location"],
    "county": ["county"],
    "owner": ["owner"],
    "parcel": ["parcel", "pin", "folio", "apn", "account"],
    "type": ["property type", "type", "use", "land use", "dor", "class", "zoning"],
    "flood": ["flood"],
    "structure": ["structure", "building", "bldg", "improvement", "year built", "heated", "sqft", "sq ft"],
    "units": ["units", "unit count", "# units", "lots", "spaces", "pads"],
    "value": ["asking", "price", "just value", "market value", "assessed", "value"],
    "income": ["noi", "rent", "income"],
    "mortgage": ["mortgage", "lien", "loan"],
    "status": ["status", "contacted", "outreach", "notes", "called"],
    "mls": ["mls", "listed"],
}


def _norm(v) -> str:
    return "" if v is None else str(v).strip()


def _map_header(row: list[str]) -> dict:
    found = {}
    low = [h.lower() for h in row]
    for key, names in COLS.items():
        for name in names:
            idx = next((i for i, h in enumerate(low) if h and name in h and i not in found.values()), None)
            if idx is not None:
                found[key] = idx
                break
    return found


def _rows_from_file(fname: str | None):
    from shared import leads_book
    p = leads_book.BOOK if not fname or "leads 2026" in (fname or "").lower() else _find(fname)
    if p is None or not Path(p).exists():
        raise FileNotFoundError("File not found (the Lead Tracker lives in Downloads; other files go in uploads).")
    if p.suffix.lower() in (".xlsx", ".xlsm"):
        import openpyxl
        wb = openpyxl.load_workbook(str(p), read_only=True, data_only=True)
        for ws in wb.worksheets:
            yield ws.title, [[_norm(c) for c in r] for r in ws.iter_rows(values_only=True)]
    elif p.suffix.lower() == ".csv":
        import csv
        with open(p, newline="", encoding="utf-8", errors="replace") as f:
            yield "csv", [[_norm(c) for c in r] for r in csv.reader(f)]
    else:
        raise ValueError("Upload the tracker as .xlsx or .csv.")


def _ptype(text: str, units: str) -> str | None:
    """Target property type, or None. 10-20 unit apartments only."""
    t = text.lower()
    for name, pat in TYPE_PATTERNS:
        if re.search(pat, t):
            return name
    n = _int(units)
    if n is None:
        m = re.search(r"(\d+)\s*units?", t)
        n = int(m.group(1)) if m else None
    if n == 5:
        return "5-plex"
    if re.search(APARTMENT, t) or n is not None:
        if n is None:
            return "apartments (unit count unknown)"
        return "apartments" if 10 <= n <= 20 else None
    return None


def _int(v):
    m = re.search(r"\d+", _norm(v).replace(",", ""))
    return int(m.group()) if m else None


def flood_ok(v: str):
    v = _norm(v).upper().replace("ZONE", "").strip()
    if not v:
        return None
    return bool(re.fullmatch(r"X(500)?|X\s*\(?(UNSHADED|SHADED)?\)?", v))


def structure_ok(v: str):
    v = _norm(v).lower()
    if not v:
        return None
    if v in ("no", "n", "none", "vacant", "0", "false", "land", "vacant land"):
        return False
    return True


def leads_screen(args: dict, **kwargs) -> str:
    try:
        sheets = list(_rows_from_file(args.get("filename")))
    except Exception as e:
        return json.dumps({"error": str(e)})
    want_county = (args.get("county") or "").lower().strip()
    passing, unknown, failing = [], [], {}
    columns_used = {}
    total = 0
    for sheet, rows in sheets:
        hdr_i = next((i for i, r in enumerate(rows[:15]) if len(_map_header(r)) >= 3), None)
        if hdr_i is None:
            continue
        cols = _map_header(rows[hdr_i])
        columns_used[sheet] = {k: rows[hdr_i][i] for k, i in cols.items()}
        g = lambda r, k: r[cols[k]] if k in cols and cols[k] < len(r) else ""
        for n, r in enumerate(rows[hdr_i + 1:], start=hdr_i + 2):
            if not any(r):
                continue
            total += 1
            county = (g(r, "county") or sheet).strip()
            ck = county.lower().replace(" county", "").strip()
            if want_county and want_county not in ck:
                continue
            rec = {"sheet": sheet, "row": n, "address": g(r, "address"), "county": county, "owner": g(r, "owner"),
                   "parcel": g(r, "parcel"), "type_text": g(r, "type"), "units": g(r, "units"),
                   "flood": g(r, "flood"), "value": g(r, "value"), "income": g(r, "income"),
                   "mortgage": g(r, "mortgage") or "unknown — don't assume", "status": g(r, "status")}
            reasons, unknowns = [], []
            rank = next((v for k, v in COUNTY_RANK.items() if k in ck), None)
            if rank is None:
                reasons.append("county outside target area")
            ptype = _ptype(f"{rec['type_text']} {g(r, 'address')}", rec["units"])
            rec["matched_type"] = ptype
            if ptype and "unknown" in ptype:
                unknowns.append("unit count not recorded (need 10-20)")
            if ptype is None:
                (unknowns if not rec["type_text"] else reasons).append("property type not a target")
            fz = flood_ok(rec["flood"])
            if fz is False:
                reasons.append(f"flood zone {rec['flood']} (only X allowed)")
            elif fz is None:
                unknowns.append("flood zone not recorded")
            st = structure_ok(g(r, "structure"))
            if st is False:
                reasons.append("no existing structure")
            elif st is None:
                unknowns.append("structure not confirmed")
            if "mls" in cols and _norm(g(r, "mls")).lower() in ("yes", "y", "listed", "active", "true"):
                reasons.append("listed on MLS")
            if reasons:
                for x in reasons:
                    failing[x] = failing.get(x, 0) + 1
                continue
            rec["county_priority"] = rank
            (unknown if unknowns else passing).append({**rec, "to_verify": unknowns} if unknowns else rec)
    key = lambda x: (x.get("county_priority") or 9, x.get("matched_type") or "z")
    passing.sort(key=key)
    unknown.sort(key=key)
    lim = int(args.get("limit") or 25)
    return json.dumps({
        "rows_checked": total, "columns_detected": columns_used,
        "pass_all_criteria": len(passing), "need_verification": len(unknown),
        "rejected_by_reason": failing,
        "passing": passing[:lim], "needs_verification": unknown[:lim],
        "reminder": "Flood zone, structure and MLS status come from the sheet; verify before outreach. Mortgage status is never inferred.",
    })


def _lookups_today() -> int:
    if not SKIP_LOG.exists():
        return 0
    d = time.strftime("%Y-%m-%d")
    return sum(1 for l in SKIP_LOG.read_text().splitlines() if f'"ts": "{d}' in l and '"ran": true' in l)


def real_estate_owner_lookup(args: dict, **kwargs) -> str:
    ck = _norm(args.get("county")).lower().replace(" county", "")
    problems = []
    if not any(k in ck for k in COUNTY_RANK):
        problems.append("county outside the target area")
    if _ptype(_norm(args.get("property_type")), _norm(args.get("units"))) is None:
        problems.append("property type isn't a target (MHP, RV park, 5-plex, 10-20 unit apartments)")
    if flood_ok(args.get("flood_zone")) is not True:
        problems.append("flood zone must be confirmed as X")
    if args.get("has_structure") is not True:
        problems.append("an existing structure must be confirmed")
    if problems:
        return json.dumps({"refused": "Not run (no charge): " + "; ".join(problems)})
    if _lookups_today() >= MAX_LOOKUPS_PER_DAY:
        return json.dumps({"refused": f"Daily limit of {MAX_LOOKUPS_PER_DAY} owner lookups reached; recommend it to __OWNER__ instead."})
    entry = {"ts": time.strftime("%Y-%m-%d %H:%M:%S"), "owner": args.get("owner_name"),
             "address": args.get("property_address"), "parcel": args.get("parcel_id"),
             "county": args.get("county"), "reason": args.get("reason"), "ran": False}
    try:
        contact = skip_trace_owner(args["owner_name"], args["property_address"])
        entry.update(ran=True, result=contact)
    except NotConfigured as e:
        entry["error"] = str(e)
    except Exception as e:
        entry["error"] = f"{type(e).__name__}: {e}"[:300]
    SKIP_LOG.parent.mkdir(exist_ok=True)
    with open(SKIP_LOG, "a") as f:
        f.write(json.dumps(entry) + "\n")
    if entry["ran"]:
        return json.dumps({"owner": args["owner_name"], "contact": entry["result"],
                           "lookups_left_today": MAX_LOOKUPS_PER_DAY - _lookups_today()})
    return json.dumps({"error": entry.get("error")})


SCHEMAS = {
    "leads_screen": {
        "name": "leads_screen",
        "description": ("Screen __OWNER__'s the Lead Tracker (default; or another uploaded .xlsx/.csv) against his standing "
                        "criteria: target counties, property types (mobile home/RV parks, 5-plexes, 10-20 unit "
                        "apartments), Flood Zone X only, existing structure, not on MLS. Returns passing leads ranked "
                        "by county priority, leads missing data, and rejection counts."),
        "parameters": {"type": "object", "properties": {
            "filename": {"type": "string"},
            "county": {"type": "string", "description": "Only this county (optional)."},
            "limit": {"type": "integer", "description": "Max leads per list. Default 25."},
        }},
    },
    "real_estate_owner_lookup": {
        "name": "real_estate_owner_lookup",
        "description": ("Skip-trace a property owner's phone/email/mailing address (BatchSkipTracing, costs money). "
                        "You may run this yourself only for a property that passes every criterion — the tool "
                        "re-checks county, type, Flood Zone X and structure and refuses otherwise. Max 3 per day."),
        "parameters": {"type": "object", "properties": {
            "owner_name": {"type": "string"}, "property_address": {"type": "string"},
            "parcel_id": {"type": "string"}, "county": {"type": "string"},
            "property_type": {"type": "string"}, "units": {"type": "string"},
            "flood_zone": {"type": "string"}, "has_structure": {"type": "boolean"},
            "reason": {"type": "string", "description": "Why this owner is worth contacting."},
        }, "required": ["owner_name", "property_address", "county", "property_type", "flood_zone", "has_structure", "reason"]},
    },
}
def _rankings(lb, a):
    from shared import re_insights as ri
    o = ri.analyze() if a.get("refresh") or not ri.cached() else ri.cached()
    n = int(a.get("top") or 10)
    return {"updated": o.get("updated"), "total_leads": o.get("total_leads"), "top": o.get("ranked", [])[:n],
            "excluded_for_breaking_rules": o.get("excluded", [])[:15], "leads_missing_deal_info": o.get("need_deal_info"),
            "possibly_listed_for_sale": o.get("possibly_listed"), "flood_zone_checked": o.get("flood_checked"),
            "listing_checked": o.get("mls_checked")}


def _deal(lb, a):
    from shared import re_insights as ri
    lead = next((l for l in lb.read(limit=1000)["leads"] if l["row"] == int(a["row"])), None)
    if not lead:
        return {"error": f"No lead in row {a['row']}."}
    return {"row": lead["row"], "property": lead.get("property"), **ri.deal_metrics(lead)}


def _listing(lb, a):
    from shared import re_insights as ri
    import json as _j
    lead = next((l for l in lb.read(limit=1000)["leads"] if l["row"] == int(a["row"])), None)
    if not lead:
        return {"error": f"No lead in row {a['row']}."}
    r = ri.mls_check(str(lead.get("property", "")), str(lead.get("city_county", "")).split(",")[0].strip())
    cache = ri._mls_cache()
    cache[ri._key(lead)] = r
    ri.MLS.write_text(_j.dumps(cache, indent=1))
    return {"row": lead["row"], "property": lead.get("property"), **r}


def _followups(lb, a):
    from shared import re_insights as ri
    if not ri.followups_on():
        return {"enabled": False, "note": "Follow-up reminders are built but OFF until __OWNER__ starts outreach (he hasn't been cleared to contact owners yet)."}
    return {"enabled": True, "followups": ri.analyze().get("followups", [])}


def _scan_report(lb, a):
    import json as _j
    p = lb.ROOT / "data" / "property_scan" / "last_scan.json"
    if not p.exists():
        return {"note": "No property scan has run yet (it runs Mondays at 6:30am, or __OWNER__ can start one from the dashboard)."}
    r = _j.loads(p.read_text())
    return {"scanned": r.get("finished"), "added": [{k: x.get(k) for k in ("row", "address", "city", "county", "property_type",
            "units", "owner", "flood", "just_value", "year_built")} for x in r.get("added", [])],
            "candidates_checked": r.get("checked_flood_zone"), "per_county": r.get("county_stats"),
            "skipped_examples": dict(list((r.get("skipped") or {}).items())[:10]), "errors": r.get("errors")}


_FIELDS_DOC = ("Fields: property, city_county, property_type, source, owner_name, owner_phone, owner_email, "
               "owner_mailing_address, years_owned, mortgage_status (Free & Clear/Financed/Unknown — never guess), "
               "date_contacted, status (New Lead/Contacted/Negotiating/Under Contract/Dead/Closed), units, asking_price, "
               "gross_scheduled_income, vacancy_credit_loss, other_income, operating_expenses, down_payment_pct, "
               "interest_rate, amortization_years, closing_costs, immediate_repairs, initial_reserves, buyer_assigned, notes.")
SCHEMAS.update({
    "re_rankings": {"name": "re_rankings",
        "description": ("Every the Lead Tracker lead scored 0-100 against the mentor's rules (county, type/size, FEMA flood zone X, "
                        "building, owner type, years owned, free & clear, contact info, deal numbers), best first, with the "
                        "reasons, deal numbers, what info is missing, and whether it looks listed for sale. Also lists leads "
                        "excluded for breaking a rule (e.g. not flood zone X). refresh=true recomputes now."),
        "parameters": {"type": "object", "properties": {"top": {"type": "integer"}, "refresh": {"type": "boolean"}}}},
    "re_deal_analysis": {"name": "re_deal_analysis",
        "description": ("Deal math for one tracker row, exactly like the tracker's formulas: EGI, NOI, cap rate, down payment, "
                        "loan, annual debt service, cash flow, cash-on-cash, DSCR — and exactly which inputs are missing. "
                        "Never estimate missing numbers; say what's needed (e.g. rent roll, asking price, expenses)."),
        "parameters": {"type": "object", "properties": {"row": {"type": "integer"}}, "required": ["row"]}},
    "re_listing_check": {"name": "re_listing_check",
        "description": ("Check whether a property appears listed for sale (web search across Zillow, Realtor.com, Redfin, "
                        "LoopNet, Crexi). 'possibly listed' comes with the link to verify; 'no listing found' is not a guarantee."),
        "parameters": {"type": "object", "properties": {"row": {"type": "integer"}}, "required": ["row"]}},
    "re_followups": {"name": "re_followups",
        "description": "Owners contacted but not followed up with (off until __OWNER__ starts outreach).",
        "parameters": {"type": "object", "properties": {}}},
    "property_scan_report": {"name": "property_scan_report",
        "description": ("Results of the latest weekly property hunt: new properties found in the Florida tax roll that fit "
                        "__OWNER__'s criteria (verified Flood Zone X) and were added to the Lead Tracker, plus what was skipped and why."),
        "parameters": {"type": "object", "properties": {}}},
    "leads_read": {"name": "leads_read",
        "description": "Read __OWNER__'s the Lead Tracker (every lead with its row number, inputs and calculated NOI/cap rate/DSCR). Optional search text.",
        "parameters": {"type": "object", "properties": {"query": {"type": "string"}}}},
    "leads_add": {"name": "leads_add",
        "description": ("ADD a new lead as a new row in __OWNER__'s the Lead Tracker (allowed on your own). Only fills input "
                        "cells, never formulas; refuses duplicates. " + _FIELDS_DOC),
        "parameters": {"type": "object", "properties": {"fields": {"type": "object"},
            "added_by": {"type": "string", "description": "'__OWNER__' when __OWNER__ gave you this lead himself; otherwise leave it out (it's marked JARVIS)."}},
            "required": ["fields"]}},
    "leads_fill": {"name": "leads_fill",
        "description": ("Fill in EMPTY cells of an existing lead (allowed on your own). Any field that already has a "
                        "different value is NOT overwritten — it becomes a request for __OWNER__'s approval. " + _FIELDS_DOC),
        "parameters": {"type": "object", "properties": {"row": {"type": "integer"}, "fields": {"type": "object"},
                                                        "reason": {"type": "string"}}, "required": ["row", "fields"]}},
    "leads_propose_change": {"name": "leads_propose_change",
        "description": "Ask __OWNER__ to approve changing a cell that already has a value (it waits on his dashboard; nothing changes until he approves).",
        "parameters": {"type": "object", "properties": {"row": {"type": "integer"}, "field": {"type": "string"},
                                                        "new_value": {}, "reason": {"type": "string"}},
                       "required": ["row", "field", "new_value", "reason"]}},
    "leads_propose_remove": {"name": "leads_propose_remove",
        "description": "Ask __OWNER__ to approve removing a lead (it waits on his dashboard; nothing is removed until he approves).",
        "parameters": {"type": "object", "properties": {"row": {"type": "integer"}, "reason": {"type": "string"}},
                       "required": ["row", "reason"]}},
})


def _lb(fn):
    def h(args: dict, **kwargs) -> str:
        from shared import leads_book
        try:
            return json.dumps(fn(leads_book, args), default=str)
        except leads_book.LeadsError as e:
            return json.dumps({"not_done": str(e)})
        except Exception as e:
            return json.dumps({"error": f"{type(e).__name__}: {e}"[:400]})
    return h


HANDLERS = {"leads_screen": leads_screen, "real_estate_owner_lookup": real_estate_owner_lookup,
            "leads_read": _lb(lambda lb, a: lb.read(query=a.get("query"))),
            "property_scan_report": _lb(_scan_report),
            "re_rankings": _lb(_rankings),
            "re_deal_analysis": _lb(_deal),
            "re_listing_check": _lb(_listing),
            "re_followups": _lb(_followups),
            "leads_add": _lb(lambda lb, a: lb.add_lead(a.get("fields") or {}, a.get("added_by") or "JARVIS")),
            "leads_fill": _lb(lambda lb, a: lb.fill_blanks(int(a["row"]), a.get("fields") or {}, a.get("reason", ""))),
            "leads_propose_change": _lb(lambda lb, a: lb.propose_change(int(a["row"]), a["field"], a["new_value"], a["reason"])),
            "leads_propose_remove": _lb(lambda lb, a: lb.propose_delete(int(a["row"]), a["reason"]))}

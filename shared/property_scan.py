"""Weekly off-market property hunt for the Real Estate Analyst.

Source: the Florida Department of Revenue's public tax roll (NAL) files — one CSV per
county listing every parcel with its DOR use code, units, buildings, owner and address
(the same source as __OWNER__'s existing the Lead Tracker rows).

__OWNER__'s standing criteria (mentor + buyer friend):
- Counties: the Florida counties typed in setup, in that priority order (kit/settings.json -> real_estate_analyst).
- Types: mobile home parks / RV parks (DOR 028), 5-plexes (DOR 008 with exactly 5 units),
  10-20 unit apartments (DOR 003 with 10-20 units).
- Must have an existing building/structure.
- Flood Zone X only — checked against FEMA's National Flood Hazard Layer for every candidate
  (address located with the US Census geocoder). Anything not confirmed Zone X is NOT added.
- Never guess mortgage status (always "Unknown").

New matches are ADDED to the Lead Tracker (add-only permission) with source "FL DOR tax roll —
found by Jarvis <date>"; a report of every step goes to data/property_scan/last_scan.json.
"""
from __future__ import annotations

import csv
import io
import json
import re
import time
import zipfile
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / "data" / "property_scan"
DOR_SITE = "https://floridarevenue.com"
ROLL_FOLDER = "/property/dataportal/Documents/PTO Data Portal/Tax Roll Data Files"
FEMA = "https://hazards.fema.gov/arcgis/rest/services/public/NFHL/MapServer/28/query"
CENSUS = "https://geocoding.geo.census.gov/geocoder/locations/onelineaddress"

COUNTIES = __import__("shared.kit", fromlist=["x"]).fl_counties()   # (DOR county no, name) in priority order, from setup
NORTH_PASCO_ZIPS: set = set()       # Starter Kit: no zip-code limits inside a county (add your own here if you want)
OCALA_CORE_ZIPS: set = set()
MAX_NEW_PER_SCAN = 15
UA = {"User-Agent": f"personal-assistant ({__import__('shared.kit', fromlist=['x']).owner_info('email', 'contact not set')})"}


def _client() -> httpx.Client:
    return httpx.Client(timeout=60, follow_redirects=True, headers=UA)


# ---- 1. find the current NAL file for each county on the DOR site ---------------------------

def _sp_folder(c: httpx.Client, server_rel: str) -> dict:
    url = f"{DOR_SITE}/property/dataportal/_api/web/GetFolderByServerRelativeUrl('{server_rel}')"
    r = c.get(url, params={"$expand": "Folders,Files"}, headers={"Accept": "application/json;odata=nometadata"})
    r.raise_for_status()
    return r.json()


def discover(report: dict) -> dict[str, str]:
    """{county_no: file URL} for the newest NAL file of each county (Final preferred over Preliminary)."""
    found: dict[str, tuple[str, str]] = {}
    with _client() as c:
        root = _sp_folder(c, ROLL_FOLDER)
        folders = [f for f in root.get("Folders", []) if "nal" in f["Name"].lower()]
        report["dor_folders"] = [f["Name"] for f in root.get("Folders", [])]

        def rank(name: str):
            yr = max([int(y) for y in re.findall(r"20\d\d", name)] or [0])
            return (yr, "final" in name.lower())
        for folder in sorted(folders, key=lambda f: rank(f["Name"]), reverse=True):
            stack = [folder["ServerRelativeUrl"]]
            while stack:
                info = _sp_folder(c, stack.pop())
                stack += [f["ServerRelativeUrl"] for f in info.get("Folders", [])]
                for f in info.get("Files", []):
                    name = f["Name"]
                    if "nal" not in name.lower():
                        continue
                    for no, cname in COUNTIES:
                        if no in found:
                            continue
                        if re.search(rf"(?<!\d){no}(?!\d)", name) or cname.lower() in name.lower():
                            found[no] = (DOR_SITE + f["ServerRelativeUrl"].replace(" ", "%20"), folder["Name"])
            if len(found) == len(COUNTIES):
                break
    report["files"] = {no: {"url": u, "folder": fo} for no, (u, fo) in found.items()}
    return {no: u for no, (u, _) in found.items()}


def _download(url: str, county_no: str, report: dict) -> Path:
    WORK.mkdir(parents=True, exist_ok=True)
    dest = WORK / f"NAL_{county_no}{Path(url).suffix or '.zip'}"
    meta = WORK / f"NAL_{county_no}.json"
    old = json.loads(meta.read_text()) if meta.exists() else {}
    with _client() as c:
        head = c.head(url)
        stamp = head.headers.get("last-modified") or head.headers.get("etag") or ""
        if dest.exists() and old.get("url") == url and stamp and old.get("stamp") == stamp:
            report.setdefault("downloads", {})[county_no] = "unchanged (cached)"
            return dest
        with c.stream("GET", url) as r:
            r.raise_for_status()
            tmp = dest.with_suffix(".part")
            with open(tmp, "wb") as f:
                for chunk in r.iter_bytes(1 << 20):
                    f.write(chunk)
            tmp.replace(dest)
    meta.write_text(json.dumps({"url": url, "stamp": stamp, "at": time.strftime("%Y-%m-%d %H:%M")}))
    report.setdefault("downloads", {})[county_no] = f"downloaded {dest.stat().st_size // 1_000_000} MB"
    return dest


def _rows(path: Path):
    if path.suffix.lower() == ".zip":
        with zipfile.ZipFile(path) as z:
            name = next(n for n in z.namelist() if n.lower().endswith(".csv"))
            with z.open(name) as raw:
                yield from csv.DictReader(io.TextIOWrapper(raw, encoding="latin-1", newline=""))
    else:
        with open(path, encoding="latin-1", newline="") as f:
            yield from csv.DictReader(f)


# ---- 2. filter by __OWNER__'s criteria ----------------------------------------------------------

def _num(v) -> float:
    try:
        return float(str(v).strip() or 0)
    except ValueError:
        return 0.0


def _ptype(uc: str, units: int) -> str | None:
    uc = uc.zfill(3)[-3:]
    if uc == "028":
        return "Mobile Home Park"          # MH parks and RV parks (and some parking lots — structure check below)
    if uc == "008" and units == 5:
        return "Apartment"                 # 5-plex
    if uc == "003" and 10 <= units <= 20:
        return "Apartment"                 # 10-20 unit apartments
    return None


def candidates(county_no: str, county: str, path: Path, report: dict) -> list[dict]:
    out, seen, stats = [], 0, {"parcels": 0, "type_match": 0, "no_structure": 0, "outside_area": 0}
    for r in _rows(path):
        stats["parcels"] += 1
        units = int(_num(r.get("NO_RES_UNTS")))
        ptype = _ptype(str(r.get("DOR_UC", "")), units)
        if not ptype:
            continue
        stats["type_match"] += 1
        if _num(r.get("NO_BULDNG")) <= 0 and _num(r.get("TOT_LVG_AREA")) <= 0 and _num(r.get("ACT_YR_BLT")) <= 0:
            stats["no_structure"] += 1
            continue
        z = str(r.get("PHY_ZIPCD", "")).strip()[:5]
        if NORTH_PASCO_ZIPS and county_no == "61" and z not in NORTH_PASCO_ZIPS:
            stats["outside_area"] += 1
            continue
        if OCALA_CORE_ZIPS and county_no == "52" and z not in OCALA_CORE_ZIPS:
            stats["outside_area"] += 1
            continue
        addr = " ".join(str(r.get("PHY_ADDR1", "")).split())
        if not addr:
            continue
        out.append({
            "county_no": county_no, "county": county, "parcel_id": str(r.get("PARCEL_ID", "")).strip(),
            "dor_uc": str(r.get("DOR_UC", "")).zfill(3), "property_type": ptype,
            # The tax roll's unit count isn't real for parks (most show "9"), so it's left blank rather than guessed.
            "units": (units or None) if str(r.get("DOR_UC", "")).zfill(3) != "028" else None,
            "address": addr, "city": str(r.get("PHY_CITY", "")).strip(), "zip": z,
            "owner": " ".join(str(r.get("OWN_NAME", "")).split()),
            "owner_mail": ", ".join(x for x in [" ".join(str(r.get("OWN_ADDR1", "")).split()),
                                                 str(r.get("OWN_CITY", "")).strip(),
                                                 f"{str(r.get('OWN_STATE', '')).strip()} {str(r.get('OWN_ZIPCD', '')).strip()}".strip()] if x),
            "just_value": int(_num(r.get("JV"))), "year_built": int(_num(r.get("ACT_YR_BLT"))) or None,
            "buildings": int(_num(r.get("NO_BULDNG"))),
        })
    report.setdefault("county_stats", {})[county] = {**stats, "candidates": len(out)}
    return out


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def _flood_zone(c: httpx.Client, address: str, city: str, zip_: str) -> tuple[str | None, str]:
    """FEMA flood zone, retried up to 3 times — the Census and FEMA servers drop connections now and then."""
    last = None
    for wait in (0, 3, 8):
        time.sleep(wait)
        try:
            return _flood_zone_once(c, address, city, zip_)
        except (httpx.TransportError, ValueError) as e:
            last = e
    raise last


def _flood_zone_once(c: httpx.Client, address: str, city: str, zip_: str) -> tuple[str | None, str]:
    g = c.get(CENSUS, params={"address": f"{address}, {city}, FL {zip_}", "benchmark": "Public_AR_Current", "format": "json"})
    matches = (g.json().get("result") or {}).get("addressMatches") or []
    if not matches:
        return None, "address not found by the Census geocoder"
    x, y = matches[0]["coordinates"]["x"], matches[0]["coordinates"]["y"]
    q = c.get(FEMA, params={"geometry": f"{x},{y}", "geometryType": "esriGeometryPoint", "inSR": "4326",
                            "spatialRel": "esriSpatialRelIntersects", "outFields": "FLD_ZONE,ZONE_SUBTY",
                            "returnGeometry": "false", "f": "json"})
    feats = q.json().get("features") or []
    if not feats:
        return None, "no FEMA flood map at that point"
    a = feats[0]["attributes"]
    return a.get("FLD_ZONE"), (a.get("ZONE_SUBTY") or "")


# ---- 3. the scan ----------------------------------------------------------------------------------

def lead_rows(to_add: list[dict]) -> list[dict]:
    """Tracker rows for found properties (parks never get a unit count — the tax roll's number isn't real)."""
    stamp = time.strftime("%Y-%m-%d")
    return [{"property": p["address"], "city_county": f"{p['city']}, {p['county']} County",
             "property_type": p["property_type"], "source": f"FL DOR tax roll — found by Jarvis {stamp}",
             "owner_name": p["owner"], "owner_mailing_address": p["owner_mail"],
             "units": None if str(p.get("dor_uc")) == "028" else p.get("units"),
             "status": "New Lead", "mortgage_status": "Unknown",
             "notes": (f"Parcel ID: {p['parcel_id']} | Found by Jarvis {stamp} | Flood zone {p['flood']} (FEMA) | "
                       f"DOR use {p['dor_uc']} | Just value ${p['just_value']:,} | Built {p['year_built'] or '?'} | "
                       f"Buildings {p['buildings']} | Listing check: {p.get('mls') or 'not checked'} (web search) | "
                       f"Verify structure and that it's not on the MLS before outreach")}
            for p in to_add]


PROGRESS: dict = {"step": "", "detail": ""}     # live progress for the dashboard


def _step(step: str, detail: str = "") -> None:
    PROGRESS.update(step=step, detail=detail)


def scan(add: bool = True, max_new: int = MAX_NEW_PER_SCAN) -> dict:
    from shared import leads_book
    _step("Step 1 of 4: finding the latest county tax roll files")
    report: dict = {"started": time.strftime("%Y-%m-%d %H:%M"), "added": [], "skipped": {}, "errors": []}
    try:
        urls = discover(report)
    except Exception as e:
        report["errors"].append(f"couldn't list the DOR tax roll files: {e}")
        return _save(report)
    existing = leads_book.read(limit=10000)["leads"]
    have_parcels = {_norm(m) for l in existing for m in re.findall(r"Parcel ID:\s*([^|]+)", str(l.get("notes", "")))}
    have_addr = {_norm(str(l.get("property", ""))) for l in existing}
    pool = []
    for i, (no, cname) in enumerate(COUNTIES, 1):
        _step("Step 2 of 4: reading the county tax rolls", f"{cname} County ({i} of {len(COUNTIES)})")
        if no not in urls:
            report["errors"].append(f"no NAL file found for {cname}")
            continue
        try:
            pool += candidates(no, cname, _download(urls[no], no, report), report)
        except Exception as e:
            report["errors"].append(f"{cname}: {e}")
    fresh = [p for p in pool if _norm(p["parcel_id"]) not in have_parcels and _norm(p["address"]) not in have_addr]
    report["candidates_total"], report["not_already_in_tracker"] = len(pool), len(fresh)
    checked, to_add = 0, []
    listing_blocked = False
    with _client() as c:
        for p in fresh:
            if checked >= max_new * 6:
                break
            checked += 1
            _step("Step 3 of 4: checking FEMA flood zones and for-sale listings",
                  f"property {checked} of up to {min(len(fresh), max_new * 6)} · {len(to_add)} match so far")
            try:
                zone, sub = _flood_zone(c, p["address"], p["city"], p["zip"])
            except Exception as e:
                report["skipped"][p["address"]] = f"flood check failed: {e}"
                continue
            if zone != "X":
                report["skipped"][p["address"]] = f"flood zone {zone or 'unknown'} {sub}".strip()
                continue
            p["flood"] = f"X{' (' + sub.lower() + ')' if sub else ''}"
            ls = {"status": "couldn't check"}
            if not listing_blocked:
                try:
                    from shared import re_insights
                    ls = re_insights.mls_check(p["address"], p["city"])
                    if ls.get("status") == "couldn't check":
                        listing_blocked = True      # search is throttling — don't hammer it; the daily check retries later
                    time.sleep(6)
                except Exception:
                    pass
            if ls.get("status") == "possibly listed":
                report["skipped"][p["address"]] = f"looks listed for sale ({ls.get('site')}: {ls.get('link')})"
                continue
            p["mls"] = ls.get("status")
            to_add.append(p)
            if len(to_add) >= max_new:
                break
            time.sleep(0.3)       # be polite to the public services
    if to_add and add:
        rows = lead_rows(to_add)
        try:
            _step("Step 4 of 4: adding the new matches to the Lead Tracker", f"{len(rows)} properties")
            res = leads_book.add_leads(rows)
            rowmap = {a["property"]: a["row"] for a in res["added"]}
            report["added"] = [{"row": rowmap.get(p["address"]), **p} for p in to_add if p["address"] in rowmap]
        except leads_book.LeadsError as e:
            report["errors"].append(f"Couldn't add to the Lead Tracker: {e} — they'll be added next scan.")
            report["found_not_added"] = to_add
            report["rows_not_added"] = rows          # ready to add with one click once the file is closed
    elif to_add:
        report["added"] = [{**p, "dry_run": True} for p in to_add]
    report["checked_flood_zone"] = checked
    return _save(report)


def _save(report: dict) -> dict:
    _step("", "")
    report["finished"] = time.strftime("%Y-%m-%d %H:%M")
    WORK.mkdir(parents=True, exist_ok=True)
    (WORK / "last_scan.json").write_text(json.dumps(report, indent=1, default=str))
    return report

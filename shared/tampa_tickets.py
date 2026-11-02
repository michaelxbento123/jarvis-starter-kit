"""Local sports tickets under the owner's price limit (Starter Kit: city, teams and price come from setup) (prices from Ticketmaster since SeatGeek stopped sharing them, Oct 22) — the Coordinator's game finder (added Oct 22, 2026).

Games: SeatGeek's public API (free client ID; __OWNER__ pastes SEATGEEK_CLIENT_ID into .env himself).
SeatGeek's `stats.lowest_price` is the cheapest ticket listed for the game right now. SeatGeek shows
all-in prices (fees included) in the US, so that is what we compare with the $100 limit. The free API does
not show individual listings, so it can't confirm two seats together; the link opens the game on SeatGeek.

__OWNER__'s choices (Oct 22) live in data/ticket_prefs.json and can be changed by asking the Coordinator:
  every sport (pro, college, soccer, other events like UFC/WWE), under $100 per ticket WITH fees, 2 tickets,
  the next 30 days, your city only, Friday nights + Saturdays + Sundays,
  the owner's teams always flagged at the top even when over the limit.
Nothing is ever bought. Prices are never guessed: no SeatGeek price → the game isn't listed as under $100.
"""
from __future__ import annotations

import json
import os
import time
from datetime import datetime, timedelta
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
PREFS = DATA / "ticket_prefs.json"
OUT = DATA / "tampa_tickets.json"
API = "https://api.seatgeek.com/2/events"

def _kit_val(key, default):
    from shared import kit
    return kit.personal("executive_assistant", key, default)


DEFAULT_PREFS = {
    "max_price": 100,             # per ticket, fees included (setup's ticket_max_price overrides it)
    "quantity": 2,
    "window_days": 30,
    "days": "fri_night_weekend",  # Friday from 5pm, all Saturday and Sunday | "weekend" | "any"
    "fri_from_hour": 17,
    "area": {"name": "", "lat": None, "lon": None, "range_mi": 20},   # name = the city from setup
    "hide_words": ["parking"],   # parking passes; the owner can add words to hide
    "hide_teams": [],
    "favorites": [],
    "notes": [],
}


def _env(name: str) -> str:
    try:
        from dotenv import dotenv_values
        v = (dotenv_values(ROOT / ".env").get(name) or "").strip()
        if v:
            return v
    except Exception:
        pass
    return (os.environ.get(name) or "").strip()


def configured() -> bool:
    return bool(_env("SEATGEEK_CLIENT_ID"))


def prefs() -> dict:
    p = dict(DEFAULT_PREFS)
    p["area"] = dict(DEFAULT_PREFS["area"], name=_kit_val("ticket_city", ""))
    teams = _kit_val("ticket_teams", [])
    p["favorites"] = [t.strip() for t in (teams.split(",") if isinstance(teams, str) else teams) if str(t).strip()]
    try:
        p["max_price"] = float(_kit_val("ticket_max_price", 100) or 100)
    except (TypeError, ValueError):
        pass
    try:
        p.update(json.loads(PREFS.read_text()))
    except Exception:
        pass
    return p


def save_prefs(p: dict) -> None:
    DATA.mkdir(exist_ok=True)
    PREFS.write_text(json.dumps(p, indent=1))


def update_prefs(action: str, value=None) -> dict:
    """hide / unhide / favorite / unfavorite a team or word, set_max (dollars), set_days, set_window, note."""
    p = prefs()
    v = (str(value).strip() if value is not None else "")
    a = (action or "").lower()
    if a == "hide" and v:
        if v.lower() not in [x.lower() for x in p["hide_teams"]]:
            p["hide_teams"].append(v)
    elif a == "unhide" and v:
        p["hide_teams"] = [x for x in p["hide_teams"] if x.lower() != v.lower()]
        p["hide_words"] = [x for x in p["hide_words"] if x.lower() != v.lower()]
    elif a == "favorite" and v:
        if v.lower() not in [x.lower() for x in p["favorites"]]:
            p["favorites"].append(v)
    elif a == "unfavorite" and v:
        p["favorites"] = [x for x in p["favorites"] if x.lower() != v.lower()]
    elif a == "set_max" and v:
        p["max_price"] = float(v.replace("$", ""))
    elif a == "set_days" and v in ("fri_night_weekend", "weekend", "any"):
        p["days"] = v
    elif a == "set_window" and v:
        p["window_days"] = max(1, min(90, int(float(v))))
    elif a == "note" and v:
        p["notes"].append(v)
    else:
        return {"ok": False, "error": f"Unknown change '{action}' or missing value.", "prefs": p}
    save_prefs(p)
    return {"ok": True, "prefs": p}


def _day_ok(dt: datetime, tbd: bool, p: dict) -> bool:
    mode = p.get("days", "fri_night_weekend")
    if mode == "any":
        return True
    wd = dt.weekday()   # Mon=0 … Sun=6
    if wd in (5, 6):
        return True
    if mode == "fri_night_weekend" and wd == 4:
        return tbd or dt.hour >= int(p.get("fri_from_hour", 17))
    return False


def _text(e: dict) -> str:
    bits = [e.get("title") or "", e.get("type") or ""]
    bits += [t.get("name", "") for t in e.get("taxonomies") or []]
    bits += [pf.get("name", "") for pf in e.get("performers") or []]
    return " ".join(bits).lower().replace("_", " ")


def _hidden(e: dict, p: dict) -> str | None:
    t = _text(e)
    for w in p.get("hide_words", []):
        w2 = w.lower()
        if (w2 in ("women", "womens") and ("women" in t)) or (w2 not in ("women", "womens") and w2 in t):
            return w
    title = (e.get("title") or "").lower()
    if title.startswith("parking"):
        return "parking"
    for team in p.get("hide_teams", []):
        if team.lower() in t:
            return team
    return None


def _favorite(e: dict, p: dict) -> str | None:
    t = _text(e)
    for f in p.get("favorites", []):
        if f.lower() in t:
            return f
    return None


def _category(e: dict) -> str:
    ty = (e.get("type") or "").lower()
    if ty in ("nfl", "nhl", "mlb", "nba"):
        return "Pro"
    if ty.startswith("ncaa") or "college" in ty:
        return "College"
    if "soccer" in ty or ty in ("mls", "usl"):
        return "Soccer"
    if "baseball" in ty:
        return "Baseball"
    return "Other"


def _fetch(p: dict) -> list[dict]:
    cid = _env("SEATGEEK_CLIENT_ID")
    sec = _env("SEATGEEK_CLIENT_SECRET")
    now = datetime.now()
    end = now + timedelta(days=int(p.get("window_days", 30)))
    a = p["area"]
    loc = ({"lat": a["lat"], "lon": a["lon"], "range": f"{a['range_mi']}mi"} if a.get("lat") is not None
           else {"venue.city": a.get("name") or ""})
    params = {"client_id": cid, **loc,
              "taxonomies.name": "sports", "datetime_local.gte": now.strftime("%Y-%m-%dT00:00:00"),
              "datetime_local.lte": end.strftime("%Y-%m-%dT23:59:59"), "per_page": 100, "sort": "datetime_local.asc"}
    if sec:
        params["client_secret"] = sec
    events: list[dict] = []
    with httpx.Client(timeout=30) as c:
        for page in range(1, 8):
            r = c.get(API, params={**params, "page": page})
            if r.status_code in (401, 403):
                raise RuntimeError("SeatGeek didn't accept the client ID in .env (SEATGEEK_CLIENT_ID). Check it was pasted exactly.")
            r.raise_for_status()
            j = r.json()
            events += j.get("events") or []
            meta = j.get("meta") or {}
            if page * int(meta.get("per_page") or 100) >= int(meta.get("total") or 0):
                break
    return events


TM_API = "https://app.ticketmaster.com/discovery/v2/events.json"
_STOP = {"tampa", "bay", "the", "university", "south", "florida", "of", "vs", "at", "and", "fc", "sc", "city", "state",
         "college", "game", "tickets", "football", "basketball", "baseball", "hockey", "soccer", "mens", "men's"}


def tm_configured() -> bool:
    return bool(_env("TICKETMASTER_API_KEY"))


def _fetch_tm(p: dict) -> list[dict]:
    """Ticketmaster's official Discovery API (free key, __OWNER__ pastes TICKETMASTER_API_KEY into .env)."""
    key = _env("TICKETMASTER_API_KEY")
    now = datetime.utcnow()
    end = now + timedelta(days=int(p.get("window_days", 30)) + 1)
    a = p["area"]
    loc = ({"latlong": f"{a['lat']},{a['lon']}", "radius": a["range_mi"], "unit": "miles"} if a.get("lat") is not None
           else {"city": a.get("name") or ""})
    params = {"apikey": key, **loc,
              "classificationName": "Sports", "startDateTime": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
              "endDateTime": end.strftime("%Y-%m-%dT%H:%M:%SZ"), "size": 200, "sort": "date,asc"}
    events: list[dict] = []
    with httpx.Client(timeout=30) as c:
        for page in range(0, 5):
            r = c.get(TM_API, params={**params, "page": page})
            if r.status_code in (401, 403):
                raise RuntimeError("Ticketmaster didn't accept the key in .env (TICKETMASTER_API_KEY). Check it was pasted exactly.")
            r.raise_for_status()
            j = r.json()
            events += (j.get("_embedded") or {}).get("events") or []
            if page + 1 >= int((j.get("page") or {}).get("totalPages") or 1):
                break
            time.sleep(0.3)
    return events


def _tm_norm(e: dict) -> dict | None:
    st = (e.get("dates") or {}).get("start") or {}
    d = st.get("localDate")
    if not d:
        return None
    tbd = bool(st.get("timeTBA") or st.get("noSpecificTime") or not st.get("localTime"))
    try:
        dt = datetime.fromisoformat(f"{d}T{st.get('localTime') or '12:00:00'}")
    except Exception:
        return None
    v = ((e.get("_embedded") or {}).get("venues") or [{}])[0]
    atts = [x.get("name", "") for x in (e.get("_embedded") or {}).get("attractions") or []]
    cls = []
    for c in e.get("classifications") or []:
        for k in ("segment", "genre", "subGenre", "type", "subType"):
            cls.append((c.get(k) or {}).get("name", ""))
    price, incl = None, False
    for pr in e.get("priceRanges") or []:
        if pr.get("min") is None:
            continue
        with_fees = "fee" in (pr.get("type") or "").lower()
        if price is None or (with_fees and not incl) or (with_fees == incl and pr["min"] < price):
            price, incl = float(pr["min"]), with_fees
    text = " ".join([e.get("name", "")] + atts + cls).lower()
    return {"src": "tm", "id": e.get("id"), "title": e.get("name"), "dt": dt, "tbd": tbd, "venue": v.get("name"),
            "city": (v.get("city") or {}).get("name"), "url": e.get("url"), "text": text, "price": price,
            "fees_included": incl, "genre": next((x for x in cls[1:2] if x), "")}


def _tokens(names: list[str]) -> set[str]:
    out = set()
    for n in names:
        for w in n.lower().replace(".", " ").replace("-", " ").split():
            if len(w) >= 4 and w not in _STOP:
                out.add(w)
    return out


def _hidden_text(text: str, title: str, p: dict) -> str | None:
    for w in p.get("hide_words", []):
        w2 = w.lower()
        if (w2 in ("women", "womens") and "women" in text) or (w2 not in ("women", "womens") and w2 in text):
            return w
    if title.lower().startswith("parking"):
        return "parking"
    for team in p.get("hide_teams", []):
        if team.lower() in text:
            return team
    return None


def _fav_text(text: str, p: dict) -> str | None:
    return next((f for f in p.get("favorites", []) if f.lower() in text), None)


# ---- Prices seen on the web (Oct 22): neither free official source shares prices any more, so Jarvis looks the
# game up with an ordinary web search and reads the "from $X" price that ticket sites show in the search results.
# Only prices printed for THAT game (same day + team names in the result) count. Never a guess; always labeled.
import re as _re
_PRICE_RE = _re.compile(
    r"(?:from|starting at|starts at|start at|as low as|get[- ]in(?: price)?(?: is| of)?|cheapest(?: tickets?)?(?: are| is| at| for)?|"
    r"low(?:est)? price(?: is| of)?|tickets? (?:start|for|at))\s*:?\s*(?:just\s*)?\$\s?(\d{1,4}(?:\.\d{2})?)", _re.I)
_NO_FEE_SITES = ("tickpick.com",)


def _date_marks(dt: datetime) -> list[str]:
    return [dt.strftime("%b %-d").lower(), dt.strftime("%B %-d").lower(), dt.strftime("%-m/%-d"), dt.strftime("%Y-%m-%d"),
            dt.strftime("%m-%d-%Y"), dt.strftime("%-m-%-d-%Y"), dt.strftime("%b. %-d").lower()]


def _web_price(title: str, dt: datetime) -> dict | None:
    from shared import web_reader
    toks = _tokens([title])
    need = 2 if len(toks) >= 2 else 1
    q = f"{title} {dt.strftime('%B %-d %Y')} tickets"
    try:
        res = web_reader.search(q, 10).get("results") or []
    except Exception:
        return None
    best = None
    for r in res:
        blob = f"{r.get('title', '')} {r.get('snippet', '')}"
        hay = blob.lower() + " " + (r.get("url") or "").lower()
        if sum(1 for w in toks if w in hay) < need:
            continue
        if not any(m in hay for m in _date_marks(dt)):
            continue
        for m in _PRICE_RE.finditer(blob):
            v = float(m.group(1))
            if v < 5 or v > 5000:
                continue
            u = r.get("url") or ""
            site = u.split("/")[2].replace("www.", "") if "//" in u else ""
            if best is None or v < best["price"]:
                best = {"price": v, "site": site, "link": u, "seen": m.group(0)[:60],
                        "fees_included": any(x in site for x in _NO_FEE_SITES)}
    return best


def refresh() -> dict:
    p = prefs()
    out = {"updated": time.strftime("%Y-%m-%d %H:%M"), "source": "SeatGeek (games) + Ticketmaster (prices)",
           "configured": configured() or tm_configured(), "prices_configured": tm_configured(),
           "max_price": p["max_price"], "quantity": p["quantity"], "window_days": p["window_days"],
           "area": p["area"]["name"], "days": p["days"], "games": [], "favorites_over": [], "no_price_games": [],
           "hidden": 0, "no_price": 0, "problems": []}
    if not out["configured"]:
        out["error"] = "Not connected yet: no SeatGeek or Ticketmaster key in .env."
        OUT.write_text(json.dumps(out, indent=1))
        return out
    sg, tm = [], []
    if configured():
        try:
            sg = _fetch(p)
        except Exception as e:
            out["problems"].append(f"Couldn't read SeatGeek: {str(e)[:160]}")
    if tm_configured():
        try:
            raw = _fetch_tm(p)
            out["tm_events"] = len(raw)
            out["tm_with_price"] = sum(1 for e in raw if e.get("priceRanges"))
            out["tm_sample_keys"] = sorted(raw[0].keys()) if raw else []
            tm = [x for x in (_tm_norm(e) for e in raw) if x]
        except Exception as e:
            out["problems"].append(f"Couldn't read Ticketmaster: {str(e)[:160]}")
    else:
        out["problems"].append("Ticket prices not connected yet (Ticketmaster key missing from .env).")
    if not sg and not tm and out["problems"]:
        out["error"] = " ".join(out["problems"])
        old = load()
        if old.get("games"):                       # keep the last good list, clearly dated
            out["games"], out["favorites_over"], out["last_good"] = old["games"], old.get("favorites_over", []), old.get("updated")
        OUT.write_text(json.dumps(out, indent=1))
        return out
    # 1) the game list: SeatGeek first, each matched to the same game on Ticketmaster (same day + team name)
    games, used_tm = [], set()
    seen = set()
    for e in sg:
        if e.get("id") in seen:
            continue
        seen.add(e.get("id"))
        try:
            dt = datetime.fromisoformat(e["datetime_local"])
        except Exception:
            continue
        v = e.get("venue") or {}
        names = [pf.get("name", "") for pf in e.get("performers") or []] or [e.get("title") or ""]
        g = {"src": "sg", "id": e.get("id"), "title": e.get("title") or e.get("short_title"), "dt": dt,
             "tbd": bool(e.get("datetime_tbd") or e.get("time_tbd")), "venue": v.get("name"), "city": v.get("city"),
             "url": e.get("url"), "text": _text(e), "price": None, "fees_included": False, "category": _category(e)}
        toks = _tokens(names)
        for i, t in enumerate(tm):
            if i in used_tm or t["dt"].date() != dt.date():
                continue
            if toks and any(w in t["text"] for w in toks):
                used_tm.add(i)
                g.update(price=t["price"], fees_included=t["fees_included"], tm_url=t["url"])
                break
        games.append(g)
    for i, t in enumerate(tm):                  # games only Ticketmaster knows about
        if i not in used_tm:
            t["category"] = t.get("genre") or "Other"
            games.append(t)
    # 2) __OWNER__'s filters
    for g in games:
        if _hidden_text(g["text"], g["title"] or "", p):
            out["hidden"] += 1
            continue
        if not _day_ok(g["dt"], g["tbd"], p):
            continue
        row = {"id": g["id"], "title": g["title"], "date": g["dt"].strftime("%Y-%m-%d"),
               "when": g["dt"].strftime("%a %b %-d") + (" (time TBD)" if g["tbd"] else g["dt"].strftime(", %-I:%M %p")),
               "venue": g["venue"], "city": g["city"], "price": g["price"], "fees_included": g["fees_included"],
               "url": g.get("tm_url") or g["url"], "category": g.get("category"), "favorite": _fav_text(g["text"], p),
               "key": f"{g['src']}:{g['id']}", "start": g["dt"].strftime("%Y-%m-%d %H:%M"), "tbd": g["tbd"],
               "tm_link": g.get("tm_url") or (g["url"] if g["src"] == "tm" else
                                               "https://www.ticketmaster.com/search?q=" + __import__("urllib.parse").parse.quote((g["title"] or "").replace("TBD at ", "").split(" - ")[0]))}
        if row["price"] is None and p.get("web_prices", True):
            w = _web_price(g["title"] or "", g["dt"])
            time.sleep(1.2)
            if w:
                row.update(price=w["price"], fees_included=w["fees_included"], price_site=w["site"], price_link=w["link"],
                           price_from="web")
        if row["price"] is None:
            out["no_price"] += 1
            (out["favorites_over"] if row["favorite"] else out["no_price_games"]).append(row)
        elif row["price"] <= float(p["max_price"]):
            out["games"].append(row)
        elif row["favorite"]:
            out["favorites_over"].append(row)
    out["games"].sort(key=lambda g: (not g["favorite"], g["date"], g["when"]))
    for k in ("favorites_over", "no_price_games"):
        out[k].sort(key=lambda g: g["date"])
    DATA.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(out, indent=1))
    return out


def load() -> dict:
    try:
        return json.loads(OUT.read_text())
    except Exception:
        return {}


def _price_text(g: dict) -> str:
    if g.get("price") is None:
        return "no price listed"
    if g.get("price_from") == "web":
        return (f"about ${g['price']:g} seen on {g.get('price_site') or 'a ticket site'}"
                + (" (no fees)" if g.get("fees_included") else " (fees may be extra)"))
    return f"from ${g['price']:g}" + (" incl. fees" if g.get("fees_included") else " + fees")


def summary_text(d: dict | None = None, limit: int = 25) -> str:
    d = d or load()
    if not d:
        return "No ticket check has run yet."
    # Oct 22: games __OWNER__ said No to are left out; ones he said Yes to are marked as on his calendar
    try:
        dec = json.loads((DATA / "ticket_decisions.json").read_text())
    except Exception:
        dec = {}
    d = dict(d)
    for k in ("games", "favorites_over", "no_price_games"):
        rows = []
        for g in d.get(k, []):
            v = dec.get(g.get("key") or "", {}).get("decision")
            if v == "no":
                continue
            if v == "yes":
                g = {**g, "title": g["title"] + " [on your calendar]"}
            rows.append(g)
        d[k] = rows
    if d.get("error") and not d.get("games"):
        return d["error"]
    if not d.get("games") and all(g.get("price") is None for g in d.get("favorites_over", [])):
        # Oct 22: neither SeatGeek nor Ticketmaster share prices through their free connections any more
        allg = sorted(d.get("favorites_over", []) + d.get("no_price_games", []), key=lambda g: (not g.get("favorite"), g["date"]))
        lines = [f"Games in {d.get('area')} on Friday nights + weekends, next {d.get('window_days')} days — checked {d.get('updated')}. "
                 "Ticket prices aren't available automatically (SeatGeek and Ticketmaster stopped sharing them), so open "
                 "the link to see what each costs:"]
        for g in allg[:limit]:
            lines.append(f"- {'★ ' if g.get('favorite') else ''}{g['title']} — {g['when']} @ {g.get('venue')} — {g.get('url')}")
        if not allg:
            lines.append("- No games on your days in the next 30 days.")
        return "\n".join(lines)
    lines = [f"Games in {d.get('area')} with tickets under ${d.get('max_price'):g}, next {d.get('window_days')} days, "
             f"Friday nights + weekends — checked {d.get('updated')}"
             + (f" (sources unreachable; list from {d['last_good']})" if d.get("last_good") else "") + ":"]
    for g in d.get("games", [])[:limit]:
        lines.append(f"- {'★ ' if g.get('favorite') else ''}{g['title']} — {g['when']} @ {g.get('venue')} — {_price_text(g)} — {g.get('url')}")
    if not d.get("games"):
        lines.append("- None with a listed price under the limit right now.")
    if len(d.get("games", [])) > limit:
        lines.append(f"- …and {len(d['games']) - limit} more.")
    if d.get("favorites_over"):
        lines.append("Your favorites (" + ", ".join(prefs().get("favorites", [])) + ") — flagged even over the limit:")
        for g in d["favorites_over"][:10]:
            lines.append(f"- ★ {g['title']} — {g['when']} @ {g.get('venue')} — {_price_text(g)} — {g.get('url')}")
    if d.get("no_price_games"):
        lines.append(f"Also on your days, but no price listed ({len(d['no_price_games'])}):")
        for g in d["no_price_games"][:8]:
            lines.append(f"- {g['title']} — {g['when']} @ {g.get('venue')} — {g.get('url')}")
    for pr in d.get("problems", []):
        lines.append(f"Note: {pr}")
    lines.append("Prices marked \"seen on\" come from ticket sites' search results today; they change fast and may not include "
                 f"fees, so open the link and check before buying {d.get('quantity', 2)} seats.")
    return "\n".join(lines)


# ---- __OWNER__'s Yes / No on each game (Oct 22) ----
DECISIONS = DATA / "ticket_decisions.json"


def decisions() -> dict:
    try:
        return json.loads(DECISIONS.read_text())
    except Exception:
        return {}


def _all_rows(d: dict | None = None) -> list[dict]:
    d = d or load()
    rows = d.get("games", []) + d.get("favorites_over", []) + d.get("no_price_games", [])
    return sorted(rows, key=lambda g: (not g.get("favorite"), g.get("date", ""), g.get("when", "")))


def card_games() -> list[dict]:
    """Games still waiting for __OWNER__'s Yes/No (Yes = added to his calendar, No = removed from the card)."""
    dec = decisions()
    out = []
    for g in _all_rows():
        if not g.get("key") or g["key"] in dec:
            continue
        out.append({"key": g["key"], "title": g["title"], "when": g["when"], "venue": g.get("venue"),
                    "price_text": _price_text(g), "url": g.get("tm_link") or g.get("url"), "favorite": bool(g.get("favorite"))})
    return out


def decide(key: str, approve: bool) -> dict:
    g = next((x for x in _all_rows() if x.get("key") == key), None)
    if not g:
        return {"ok": False, "message": "That game isn't on the list anymore."}
    dec = decisions()
    if key in dec:
        return {"ok": True, "message": "Already done."}
    msg = ""
    if approve:
        from shared import calendar_book as cb
        link = g.get("tm_link") or g.get("url")
        notes = (f"Tickets (Ticketmaster): {link}\n"
                 + (f"Price seen: {_price_text(g)} (checked {load().get('updated')}) — check before buying 2 seats.\n" if g.get("price") is not None else "")
                 + "Added by Jarvis when you tapped Yes.")
        loc = ", ".join(x for x in (g.get("venue"), g.get("city")) if x)
        try:
            if g.get("tbd"):
                r = cb.add(g["title"], g["date"], all_day=True, location=loc, notes="Game time not announced yet.\n" + notes,
                           source="__OWNER__ said yes (cheap games)")
            else:
                st = datetime.strptime(g["start"], "%Y-%m-%d %H:%M")
                r = cb.add(g["title"], g["start"], (st + timedelta(hours=3)).strftime("%Y-%m-%d %H:%M"), location=loc,
                           notes=notes, source="__OWNER__ said yes (cheap games)")
        except Exception as e:
            return {"ok": False, "message": f"Couldn't add it to your calendar: {str(e)[:150]}"}
        msg = f"Added to your Apple Calendar: {g['title']} — {r.get('when', g['when'])}, with the Ticketmaster link."
    else:
        msg = f"Removed: {g['title']}."
    dec[key] = {"decision": "yes" if approve else "no", "title": g["title"], "date": g.get("date"),
                "at": time.strftime("%Y-%m-%d %H:%M")}
    DECISIONS.write_text(json.dumps(dec, indent=1))
    try:
        from shared import decisions as _d
        _d.record("tickets", "approved" if approve else "rejected",
                  f"{'Add to calendar' if approve else 'Not interested in'}: {g['title']} ({g.get('date')})", key=f"tickets|{key}")
    except Exception:
        pass
    return {"ok": True, "message": msg}

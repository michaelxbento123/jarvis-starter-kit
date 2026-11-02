"""__OWNER__'s Yahoo Fantasy Football league, READ-ONLY (Yahoo Fantasy Sports API, "Read" permission).
Jarvis never makes moves — no adds, drops, trades or lineup changes; __OWNER__ does those in the Yahoo app.

Connecting (one time): __OWNER__ creates a free Yahoo developer app (Installed Application, redirect
https://localhost:8080, Fantasy Sports: Read), pastes the Client ID and Secret into the dashboard, signs in
to Yahoo, and pastes back the address Yahoo sends him to (it contains ?code=...). Keys and tokens are saved
in data/yahoo_fantasy.json (never leaves the Mac; data/ is not backed up to GitHub).
"""
from __future__ import annotations

import base64
import json
import re
import time
import urllib.parse
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
CFG = ROOT / "data" / "yahoo_fantasy.json"
REDIRECT = "https://localhost:8080"
AUTH = "https://api.login.yahoo.com/oauth2/request_auth"
TOKEN = "https://api.login.yahoo.com/oauth2/get_token"
API = "https://fantasysports.yahooapis.com/fantasy/v2"
LEAGUE_NAME = __import__("shared.kit", fromlist=["x"]).personal("fantasy_football", "league_name", "")   # from setup
TEAM_NAME = __import__("shared.kit", fromlist=["x"]).personal("fantasy_football", "team_name", "")


class YahooError(Exception):
    pass


NOT_AUTHORIZED = ("Yahoo says your Jarvis app isn't allowed to read Fantasy Sports yet. Fix: open "
                  "developer.yahoo.com/apps, click your Jarvis app, make sure API Permissions has Fantasy Sports "
                  "checked with Read selected, and save. Then click “Reconnect Yahoo” here and sign in again.")


def reconnect() -> dict:
    """Keep the app keys, forget the sign-in, so __OWNER__ can sign in again (e.g. after changing app permissions)."""
    c = _cfg()
    for k in ("access_token", "refresh_token", "expires", "connected_at", "team_key", "league_key"):
        c.pop(k, None)
    _save(c)
    return {"ok": True, "signin_url": signin_url() if c.get("client_id") else None}


def _cfg() -> dict:
    try:
        return json.loads(CFG.read_text())
    except Exception:
        return {}


def _save(c: dict) -> None:
    CFG.parent.mkdir(exist_ok=True)
    CFG.write_text(json.dumps(c, indent=1))
    try:
        CFG.chmod(0o600)
    except Exception:
        pass


def status() -> dict:
    c = _cfg()
    if not c.get("client_id"):
        return {"connected": False, "step": "keys", "message": "Yahoo isn't connected yet (no app keys)."}
    if not c.get("refresh_token"):
        return {"connected": False, "step": "signin", "message": "Keys saved — sign in to Yahoo to finish connecting.",
                "signin_url": signin_url()}
    return {"connected": True, "league": c.get("league_name"), "team": c.get("team_name"), "since": c.get("connected_at")}


def save_keys(client_id: str, client_secret: str) -> dict:
    client_id, client_secret = (client_id or "").strip(), (client_secret or "").strip()
    if len(client_id) < 20 or len(client_secret) < 10:
        raise YahooError("Those don't look like Yahoo keys — copy the full Client ID and Client Secret from your Yahoo app page.")
    _save({"client_id": client_id, "client_secret": client_secret})
    return {"ok": True, "signin_url": signin_url()}


def signin_url() -> str:
    c = _cfg()
    return AUTH + "?" + urllib.parse.urlencode({"client_id": c.get("client_id", ""), "redirect_uri": REDIRECT,
                                                "response_type": "code", "language": "en-us", "scope": "fspt-r"})


def _basic(c: dict) -> str:
    return "Basic " + base64.b64encode(f"{c['client_id']}:{c['client_secret']}".encode()).decode()


def finish_signin(pasted: str) -> dict:
    """pasted = the whole localhost address Yahoo redirected to (or just the code)."""
    c = _cfg()
    if not c.get("client_id"):
        raise YahooError("Save the Yahoo keys first.")
    m = re.search(r"[?&]code=([^&#\s]+)", pasted or "")
    code = urllib.parse.unquote(m.group(1)) if m else (pasted or "").strip()
    if not code or " " in code or len(code) < 4:
        raise YahooError("Paste the whole address from the browser bar after you clicked Agree (it contains code=…).")
    r = httpx.post(TOKEN, headers={"Authorization": _basic(c), "Content-Type": "application/x-www-form-urlencoded"},
                   data={"grant_type": "authorization_code", "redirect_uri": REDIRECT, "code": code}, timeout=30)
    if r.status_code != 200:
        raise YahooError(f"Yahoo didn't accept that sign-in ({r.status_code}: {r.text[:160]}). The code only works once and "
                         "for a few minutes — click Sign in to Yahoo again and paste the new address right away.")
    t = r.json()
    c.update({"access_token": t["access_token"], "refresh_token": t["refresh_token"],
              "expires": time.time() + int(t.get("expires_in", 3600)) - 120,
              "connected_at": time.strftime("%Y-%m-%d %H:%M")})
    _save(c)
    found = find_my_team()
    return {"ok": True, **found}


def _token() -> str:
    c = _cfg()
    if not c.get("refresh_token"):
        raise YahooError("Yahoo isn't connected yet — use Connect Yahoo on the Fantasy Football card.")
    if time.time() < c.get("expires", 0):
        return c["access_token"]
    r = httpx.post(TOKEN, headers={"Authorization": _basic(c), "Content-Type": "application/x-www-form-urlencoded"},
                   data={"grant_type": "refresh_token", "redirect_uri": REDIRECT, "refresh_token": c["refresh_token"]}, timeout=30)
    if r.status_code != 200:
        raise YahooError(f"Yahoo sign-in expired ({r.status_code}) — reconnect Yahoo on the Fantasy Football card.")
    t = r.json()
    c.update({"access_token": t["access_token"], "refresh_token": t.get("refresh_token", c["refresh_token"]),
              "expires": time.time() + int(t.get("expires_in", 3600)) - 120})
    _save(c)
    return c["access_token"]


def get(path: str) -> dict:
    sep = "&" if "?" in path else "?"
    for attempt in range(3):
        try:
            r = httpx.get(f"{API}/{path}{sep}format=json", headers={"Authorization": f"Bearer {_token()}"}, timeout=40)
        except httpx.HTTPError as e:
            if attempt == 2:
                raise YahooError(f"Couldn't reach Yahoo: {e}")
            time.sleep(2)
            continue
        if r.status_code == 401 and attempt < 2:
            c = _cfg()
            c["expires"] = 0
            _save(c)
            continue
        if r.status_code == 999 or r.status_code == 429:
            time.sleep(5)
            continue
        if r.status_code == 403 and "not authorized" in r.text.lower().replace("authorize ", "authorized "):
            raise YahooError(NOT_AUTHORIZED)
        if r.status_code != 200:
            raise YahooError(f"Yahoo error {r.status_code}: {r.text[:200]}")
        return r.json()
    raise YahooError("Yahoo is rate-limiting right now; try again in a few minutes.")


# ---- Yahoo's JSON is deeply nested: lists of single-key dicts. These helpers flatten it. --------------

def _merge(x) -> dict:
    """Flatten Yahoo's [[{a},{b},[{c}]], {d}] style into one dict."""
    out: dict = {}
    if isinstance(x, list):
        for i in x:
            if isinstance(i, (list, dict)):
                out.update(_merge(i))
    elif isinstance(x, dict):
        for k, v in x.items():
            out[k] = v
    return out


def _items(container: dict, name: str) -> list:
    """Yahoo collections: {"0": {name: ...}, "1": {...}, "count": n}."""
    if not isinstance(container, dict):
        return []
    return [v[name] for k, v in container.items() if k.isdigit() and isinstance(v, dict) and name in v]


def _find(obj, key):
    if isinstance(obj, dict):
        if key in obj:
            return obj[key]
        for v in obj.values():
            r = _find(v, key)
            if r is not None:
                return r
    elif isinstance(obj, list):
        for v in obj:
            r = _find(v, key)
            if r is not None:
                return r
    return None


def _player(p) -> dict:
    """One player entry -> a flat dict."""
    base = p[0] if isinstance(p, list) and p and isinstance(p[0], list) else p
    d = _merge(base)
    extra = _merge(p[1:]) if isinstance(p, list) and len(p) > 1 else {}
    sel = extra.get("selected_position")
    slot = _merge(sel).get("position") if sel else None
    own = extra.get("percent_owned") or d.get("percent_owned")
    own_val = _merge(own).get("value") if own else None
    elig = [e.get("position") for e in (d.get("eligible_positions") or []) if isinstance(e, dict)]
    return {"name": (d.get("name") or {}).get("full"), "player_key": d.get("player_key"),
            "team": (d.get("editorial_team_abbr") or "").upper(), "position": d.get("display_position") or d.get("primary_position"),
            "eligible": elig, "slot": slot, "yahoo_status": d.get("status") or "", "yahoo_status_note": d.get("status_full") or "",
            "injury_note": d.get("injury_note") or "", "bye_week": (d.get("bye_weeks") or {}).get("week"),
            "percent_owned": own_val, "headshot": _headshot(d)}


def _headshot(d: dict) -> str | None:
    u = (d.get("headshot") or {}).get("url") or d.get("image_url")
    if not u:
        return None
    # Yahoo wraps the real image in a resizer URL; the original (bigger, sharper) is the last https:// part.
    i = u.rfind("https://")
    return u[i:] if i > 0 else u


def _points(container) -> dict:
    """player_key -> points from a players/stats response."""
    out = {}
    ps = _find(container, "players")
    for p in _items(ps, "player") if isinstance(ps, dict) else []:
        base = _merge(p[0] if isinstance(p, list) and p and isinstance(p[0], list) else p)
        extra = _merge(p[1:]) if isinstance(p, list) else {}
        pts = (extra.get("player_points") or {}).get("total")
        if base.get("player_key") and pts is not None:
            try:
                out[base["player_key"]] = float(pts)
            except (TypeError, ValueError):
                pass
    return out


def roster_points(week: int) -> dict:
    """__OWNER__'s players: points this week and season total (Yahoo's own scoring for his league)."""
    _, tk = _keys()
    wk = _points(get(f"team/{tk}/roster;week={int(week)}/players/stats;type=week;week={int(week)}"))
    try:
        season = _points(get(f"team/{tk}/roster;week={int(week)}/players/stats;type=season"))
    except Exception:
        season = {}
    return {"week": wk, "season": season}


def _players_from(container) -> list[dict]:
    ps = _find(container, "players")
    return [_player(p) for p in _items(ps, "player")] if isinstance(ps, dict) else []


def find_my_team() -> dict:
    """Finds __OWNER__'s NFL team for the current season (prefers the team and league named in setup)."""
    j = get("users;use_login=1/games;game_keys=nfl/teams")
    teams = []
    games = _find(j, "games") or {}
    for g in _items(games, "game"):
        season = _merge(g[0] if isinstance(g, list) else g).get("season")
        ts = _find(g, "teams") or {}
        for t in _items(ts, "team"):
            d = _merge(t)
            teams.append({"team_key": d.get("team_key"), "team_name": d.get("name"), "season": season})
    if not teams:
        raise YahooError("Yahoo shows no NFL fantasy teams on this account.")
    teams.sort(key=lambda t: str(t.get("season")), reverse=True)
    cur = [t for t in teams if t["season"] == teams[0]["season"]]
    pick = next((t for t in cur if (t["team_name"] or "").lower() == TEAM_NAME.lower()), cur[0])
    league_key = ".".join(pick["team_key"].split(".")[:3])
    lj = get(f"league/{league_key}")
    lname = _merge(_find(lj, "league")).get("name")
    c = _cfg()
    c.update({"team_key": pick["team_key"], "team_name": pick["team_name"], "league_key": league_key,
              "league_name": lname, "season": pick["season"]})
    _save(c)
    return {"league": lname, "team": pick["team_name"], "season": pick["season"], "other_teams_this_season": [t["team_name"] for t in cur]}


def _keys() -> tuple[str, str]:
    c = _cfg()
    if not c.get("team_key"):
        find_my_team()
        c = _cfg()
    return c["league_key"], c["team_key"]


def league_info() -> dict:
    lk, _ = _keys()
    j = get(f"league/{lk}/settings")
    lg = _find(j, "league")
    meta = _merge(lg[0] if isinstance(lg, list) else lg)
    st = _find(j, "settings")
    st = _merge(st) if st else {}
    slots = [_merge(r).get("roster_position", r) for r in (st.get("roster_positions") or [])]
    slots = [{"position": s.get("position"), "count": s.get("count")} for s in slots if isinstance(s, dict)]
    stat_mods = {}
    for m in ((st.get("stat_modifiers") or {}).get("stats") or []):
        s = m.get("stat", {})
        stat_mods[str(s.get("stat_id"))] = s.get("value")
    ppr = stat_mods.get("11")   # stat 11 = receptions
    return {"league": meta.get("name"), "current_week": meta.get("current_week"), "start_week": meta.get("start_week"),
            "end_week": meta.get("end_week"), "num_teams": meta.get("num_teams"), "roster_slots": slots,
            "points_per_reception": ppr, "waiver_type": st.get("waiver_type"), "waiver_rule": st.get("waiver_rule"),
            "uses_faab": st.get("uses_faab"), "trade_end_date": st.get("trade_end_date")}


def current_week() -> int:
    lk, _ = _keys()
    meta = _merge(_find(get(f"league/{lk}"), "league"))
    return int(meta.get("current_week") or 1)


def roster(week: int | None = None, team_key: str | None = None) -> dict:
    _, tk = _keys()
    tk = team_key or tk
    w = f";week={int(week)}" if week else ""
    j = get(f"team/{tk}/roster{w}/players")
    team = _merge(_find(j, "team"))
    return {"team": team.get("name"), "team_key": team.get("team_key"), "players": _players_from(j)}


def matchup(week: int | None = None) -> dict:
    _, tk = _keys()
    week = week or current_week()
    j = get(f"team/{tk}/matchups;weeks={int(week)}")
    m = _find(j, "matchup") or {}
    teams = _items(_find(m, "teams") or {}, "team")
    out = []
    for t in teams:
        d = _merge(t)
        out.append({"team": d.get("name"), "team_key": d.get("team_key"),
                    "points": (d.get("team_points") or {}).get("total"),
                    "projected": (d.get("team_projected_points") or {}).get("total"),
                    "win_probability": d.get("win_probability"), "logo": ((d.get("team_logos") or [{}])[0].get("team_logo") or {}).get("url")})
    opp = next((t for t in out if t["team_key"] != tk), None)
    me = next((t for t in out if t["team_key"] == tk), None)
    return {"week": week, "teams": out, "opponent": opp, "me": me}


def free_agents(position: str = "", count: int = 25) -> list[dict]:
    """Available players (free agents and waivers), most-owned first."""
    lk, _ = _keys()
    pos = f";position={position.upper()}" if position else ""
    out = []
    for start in range(0, max(1, min(count, 50)), 25):
        j = get(f"league/{lk}/players;status=A{pos};sort=OR;start={start};count=25/percent_owned")
        out += _players_from(j)
    out.sort(key=lambda p: -(float(p.get("percent_owned") or 0)))
    return out[:count]


def standings() -> list[dict]:
    lk, _ = _keys()
    j = get(f"league/{lk}/standings")
    out = []
    for t in _items(_find(j, "teams") or {}, "team"):
        d = _merge(t)
        ts = d.get("team_standings") or {}
        ot = ts.get("outcome_totals") or {}
        out.append({"team": d.get("name"), "rank": ts.get("rank"), "wins": ot.get("wins"), "losses": ot.get("losses"),
                    "ties": ot.get("ties"), "points_for": ts.get("points_for")})
    return sorted(out, key=lambda x: int(x["rank"] or 99))



# =====================================================================================================
# WEB MODE (Oct 16 2026): Yahoo now blocks personal apps from its Fantasy API unless approved, so Jarvis
# reads the league through its own browser instead (shared/yahoo_web.py). The functions below replace the
# API versions above with the same shapes, so the agent's tools and the lineup view work unchanged.
# =====================================================================================================
import subprocess as _sp
import sys as _sys

_api_status, _api_roster, _api_matchup, _api_free_agents = status, roster, matchup, free_agents
_api_standings, _api_league_info, _api_current_week, _api_roster_points = standings, league_info, current_week, roster_points
MAX_AGE_MIN = 180


def _web():
    from shared import yahoo_web
    return yahoo_web


def run_web(*args, timeout: int = 180) -> dict:
    """Runs a yahoo_web command in its own process (a browser problem can't affect Jarvis)."""
    try:
        r = _sp.run([_sys.executable, "-m", "shared.yahoo_web", *map(str, args)], cwd=str(ROOT), capture_output=True,
                    text=True, timeout=timeout)
    except _sp.TimeoutExpired:
        return {"ok": False, "message": "Yahoo took too long to load — try again in a minute."}
    out = (r.stdout or "").split("@@RESULT@@")
    if len(out) < 2:
        msg = (r.stderr or r.stdout or "").strip().splitlines()[-1:] or ["no output"]
        if "No module named 'playwright'" in (r.stderr or "") or "Executable doesn't exist" in (r.stderr or ""):
            return {"ok": False, "message": "The browser Jarvis uses for Yahoo isn't installed yet — restart Jarvis (it installs it automatically)."}
        return {"ok": False, "message": f"Couldn't read Yahoo: {msg[0][:200]}"}
    return json.loads(out[-1])


def _age_min(ts: str | None) -> float:
    try:
        return (time.time() - time.mktime(time.strptime(ts, "%Y-%m-%d %H:%M"))) / 60
    except Exception:
        return 1e9


_bg = {"running": False}


def refresh_in_background() -> None:
    import threading
    if _bg["running"]:
        return
    _bg["running"] = True

    def go():
        try:
            run_web("scrape")
        finally:
            _bg["running"] = False
    threading.Thread(target=go, daemon=True).start()


def _cached(max_age_min: float = MAX_AGE_MIN) -> dict:
    """The saved lineup right away; if it's over 30 minutes old a fresh read starts in the background.
    Only waits for Yahoo when nothing has been saved yet."""
    c = _web().cached_roster()
    if c and _age_min(c.get("updated")) > 30:
        refresh_in_background()
        return c
    if not c:
        r = run_web("scrape")
        if not r.get("ok"):
            if c:
                return {**c, "stale_warning": r.get("message")}
            raise YahooError(r.get("message", "Couldn't read Yahoo."))
        c = _web().cached_roster()
    return c


def status() -> dict:
    w = _web()
    st = w.state()
    if not st.get("team_url"):
        return {"connected": False, "step": "web_login", "mode": "web",
                "message": "Sign in to Yahoo once in Jarvis's browser window so it can read your league."}
    c = w.cached_roster()
    return {"connected": True, "mode": "web", "league": LEAGUE_NAME, "team": st.get("team_name"),
            "since": st.get("logged_in_at"), "last_update": c.get("updated"), "needs_login": bool(st.get("needs_login"))}


def roster(week: int | None = None, team_key: str | None = None) -> dict:
    if team_key:
        raise YahooError("Opponent rosters aren't available in browser mode — use the matchup text instead.")
    c = _cached()
    if week and c.get("week") and int(week) != int(c["week"]):
        saved = _j_week(int(week))
        if saved and _age_min(saved.get("updated")) < (30 if int(week) >= int(c["week"]) else 24 * 60):
            c = saved
        else:
            r = run_web("scrape", int(week), timeout=120)
            if not r.get("ok"):
                raise YahooError(r.get("message", "Couldn't read that week."))
            c = r
    return {"team": _web().state().get("team_name"), "team_key": "web", "players": c.get("players", []),
            "week": c.get("week"), "updated": c.get("updated"), "stale_warning": c.get("stale_warning"),
            "page_text": c.get("page_text", "")}


def _j_week(week: int) -> dict:
    try:
        return json.loads((ROOT / "data" / "fantasy" / f"web_week_{week}.json").read_text())
    except Exception:
        return {}


def roster_points(week: int) -> dict:
    c = roster(week)
    return {"week": {p["player_key"]: p.get("points") for p in c["players"] if p.get("points") is not None}, "season": {}}


def current_week() -> int:
    c = _web().cached_roster()
    if c.get("week"):
        return int(c["week"])
    from datetime import date
    return max(1, min(18, ((date.today() - date(date.today().year, 9, 4)).days // 7) + 1))


def league_info() -> dict:
    c = _web().cached_roster()
    return {"league": LEAGUE_NAME, "current_week": c.get("week") or current_week(), "points_per_reception": None,
            "record": (c.get("header") or {}).get("record"), "rank": (c.get("header") or {}).get("rank"),
            "note": "Read from the Yahoo website (browser mode)."}


def matchup(week: int | None = None) -> dict:
    c = _cached()
    mu = c.get("matchup") or _web().parse_matchup(c.get("page_text", ""))
    return {"week": c.get("week"), "me": mu.get("me"), "opponent": mu.get("opponent"), "matchup_page_text": c.get("matchup_text", "")[:2500],
            "note": "From Yahoo's matchup page text: it names your opponent, both scores and Yahoo's projections."}


def free_agents(position: str = "", count: int = 25) -> list[dict]:
    r = run_web("free_agents", position or "", int(count))
    if not r.get("ok"):
        raise YahooError(r.get("message", "Couldn't read the players list."))
    return r.get("players", [])


def standings() -> list[dict]:
    c = _cached()
    rows = []
    for t in c.get("standings_tables") or []:
        for r in t.get("rows", []):
            rows.append(" | ".join(x for x in r.get("cells", []) if x))
    return [{"row": r} for r in rows[:16]]

"""Fantasy Football agent tools — __OWNER__'s Yahoo league, READ-ONLY. Never adds, drops, trades or sets lineups;
it recommends and __OWNER__ makes the moves in the Yahoo app. Data: Yahoo (league/roster/waivers), Sleeper
(injuries, practice reports, depth charts) and nflverse (snap counts, targets, carries)."""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
RECS = _ROOT / "data" / "fantasy" / "recommendations.jsonl"

SCHEMAS = {
    "ff_status": {"name": "ff_status", "description": "Is __OWNER__'s Yahoo league connected; league, team, current week, roster slots and scoring (PPR).",
                  "parameters": {"type": "object", "properties": {}}},
    "ff_my_team": {"name": "ff_my_team",
        "description": ("__OWNER__'s roster for a week (default: current) with each player's lineup slot, bye week, Yahoo injury "
                        "status, AND snap % and usage (targets, target share, carries) for the last 4 games plus injury/practice "
                        "report and depth chart. Use this for every start/sit decision."),
        "parameters": {"type": "object", "properties": {"week": {"type": "integer"}}}},
    "ff_matchup": {"name": "ff_matchup", "description": "This week's opponent in the league, their roster with injuries, and the league standings.",
                   "parameters": {"type": "object", "properties": {"week": {"type": "integer"}}}},
    "ff_free_agents": {"name": "ff_free_agents",
        "description": ("Available players (free agents and waivers) at a position (QB, RB, WR, TE, K, DEF, or blank for all), "
                        "most-owned first, with snap % trend and usage for the top ones. Use for waiver pickups."),
        "parameters": {"type": "object", "properties": {"position": {"type": "string"}, "count": {"type": "integer", "description": "Default 15, max 40."},
                                                         "details_for_top": {"type": "integer", "description": "How many to pull snap/usage for (default 8)."}}}},
    "ff_player": {"name": "ff_player", "description": "One NFL player's snap % and usage by week, injury and practice status, depth chart.",
                  "parameters": {"type": "object", "properties": {"name": {"type": "string"}, "team": {"type": "string", "description": "NFL team abbreviation, e.g. DET"}},
                                 "required": ["name"]}},
    "ff_save_recommendation": {"name": "ff_save_recommendation",
        "description": ("Save your finished recommendation so it shows on the Fantasy Football card: kind = waivers / lineup / "
                        "final_check / trade / other; summary = 1-2 lines; full = the whole recommendation; co_manager_text = "
                        "a short version __OWNER__ can forward to a friend or co-manager."),
        "parameters": {"type": "object", "properties": {"kind": {"type": "string"}, "summary": {"type": "string"}, "full": {"type": "string"},
                                                         "co_manager_text": {"type": "string"}}, "required": ["kind", "summary", "full"]}},
    "ff_recent_recommendations": {"name": "ff_recent_recommendations", "description": "Your last recommendations (to stay consistent and follow up).",
                                  "parameters": {"type": "object", "properties": {}}},
}


def _yf():
    from shared import yahoo_fantasy
    return yahoo_fantasy


def _nfl():
    from shared import nfl_data
    return nfl_data


def _no_proj(d):
    """__OWNER__: ignore Yahoo's projected points completely — so the advisor never even sees them."""
    if isinstance(d, dict):
        return {k: _no_proj(v) for k, v in d.items() if "proj" not in k.lower()}
    if isinstance(d, list):
        return [_no_proj(x) for x in d]
    if isinstance(d, str) and "proj" in d.lower():
        return re.sub(r"[^\n]*proj[^\n]*", "", d, flags=re.I)
    return d


def _with_details(p: dict) -> dict:
    try:
        rep = _nfl().player_report(p.get("name") or "", p.get("team") or "")
    except Exception as e:
        rep = {"data_error": str(e)[:120]}
    if p.get("position") == "DEF":
        rep = {}
    return {**p, **{k: v for k, v in rep.items() if k not in ("name", "team")}}


def ff_status(a: dict) -> dict:
    s = _yf().status()
    if not s.get("connected"):
        return s
    try:
        s["league_info"] = _yf().league_info()
    except Exception as e:
        s["league_info_error"] = str(e)[:200]
    return s


def pending_moves() -> list[str]:
    """__OWNER__'s pending waiver claims / adds / drops, read from his Yahoo team page (refreshed every 30 min-3 h)."""
    try:
        root = Path(__file__).resolve().parent.parent.parent
        txt = json.loads((root / "data" / "fantasy" / "web_roster.json").read_text()).get("page_text", "")
    except Exception:
        return []
    i = txt.find("Pending Transactions")
    if i < 0:
        return []
    block = txt[i:i + 1500].split("Edit Waiver Priority")[0]
    return [re.sub(r"\s+", " ", m).strip() for m in re.findall(r"((?:Waiver \d+ \([^)]*\)|Add|Drop|Trade)[^\ue000-\uf8ff]*?)(?= View Details)", block)]


def ff_my_team(a: dict) -> dict:
    r = _yf().roster(a.get("week"))
    r["pending_moves"] = pending_moves() or "none"
    r["players"] = [_with_details(p) for p in r["players"]]
    r["note"] = "pending_moves = __OWNER__'s waiver claims waiting to process (claims process Wednesday) — plan around them. slot BN = bench, IR = injured reserve. Snap % and usage are from nflverse (last 4 games); injuries from Sleeper. Projections removed (__OWNER__'s rule)."
    return _no_proj(r)


def ff_matchup(a: dict) -> dict:
    m = _yf().matchup(a.get("week"))
    if m.get("opponent"):
        try:
            opp = _yf().roster(a.get("week"), m["opponent"]["team_key"])
            m["opponent_roster"] = [{k: p.get(k) for k in ("name", "team", "position", "slot", "yahoo_status", "bye_week")} for p in opp["players"]]
        except Exception as e:
            m["opponent_roster_error"] = str(e)[:160]
    try:
        m["standings"] = _yf().standings()
    except Exception:
        pass
    return _no_proj(m)


def ff_free_agents(a: dict) -> dict:
    n = max(1, min(int(a.get("count") or 15), 40))
    top = max(0, min(int(a.get("details_for_top") or 8), 15))
    ps = _yf().free_agents(a.get("position") or "", n)
    return _no_proj({"available": [_with_details(p) if i < top else p for i, p in enumerate(ps)],
            "note": "Recommend only players who could START in __OWNER__'s lineup — not bench depth."})


def ff_player(a: dict) -> dict:
    return _no_proj(_nfl().player_report(a["name"], a.get("team") or ""))


def ff_save_recommendation(a: dict) -> dict:
    RECS.parent.mkdir(parents=True, exist_ok=True)
    row = {"ts": time.strftime("%Y-%m-%d %H:%M"), "kind": a.get("kind", "other"), "summary": a.get("summary", ""),
           "full": a.get("full", ""), "co_manager_text": a.get("co_manager_text", "")}
    with open(RECS, "a") as f:
        f.write(json.dumps(row) + "\n")
    return {"saved": True, "shows_on": "the Fantasy Football card on the dashboard"}


def recent(n: int = 6) -> list[dict]:
    if not RECS.exists():
        return []
    out = []
    for line in RECS.read_text().splitlines()[-n:]:
        try:
            out.append(json.loads(line))
        except Exception:
            pass
    return out


def ff_recent_recommendations(a: dict) -> dict:
    return {"recent": recent(8)}


def _w(fn):
    def h(args: dict, **kwargs) -> str:
        try:
            return json.dumps(fn(args or {}), default=str)
        except Exception as e:
            return json.dumps({"error": f"{type(e).__name__}: {e}"[:400]})
    return h


HANDLERS = {k: _w(globals()[k]) for k in SCHEMAS}

"""Free NFL data for the Fantasy Football agent (no keys needed):
- Sleeper's public player database: injury status, practice participation, depth chart, team.
- nflverse (open NFL data on GitHub): weekly snap counts (% of offensive snaps) and usage
  (targets, target share, carries, receptions).
Cached in data/fantasy/ (refreshed every 6 hours during the season)."""
from __future__ import annotations

import csv
import io
import json
import re
import time
from datetime import date
from pathlib import Path

import httpx

DIR = Path(__file__).resolve().parents[1] / "data" / "fantasy"
SLEEPER = "https://api.sleeper.app/v1/players/nfl"
NFLVERSE = "https://github.com/nflverse/nflverse-data/releases/download"
MAX_AGE = 6 * 3600


def season() -> int:
    t = date.today()
    return t.year if t.month >= 3 else t.year - 1


def norm(name: str) -> str:
    n = re.sub(r"[^a-z ]", "", (name or "").lower().replace("-", " "))
    n = re.sub(r"\b(jr|sr|ii|iii|iv|v)\b", "", n)
    return " ".join(n.split())


def _fresh(p: Path) -> bool:
    return p.exists() and time.time() - p.stat().st_mtime < MAX_AGE


def _get(url: str) -> httpx.Response:
    r = httpx.get(url, follow_redirects=True, timeout=90)
    r.raise_for_status()
    return r


def sleeper_players() -> dict:
    p = DIR / "sleeper_players.json"
    if not _fresh(p):
        try:
            raw = _get(SLEEPER).json()
            slim = {}
            for pid, d in raw.items():
                if d.get("position") not in ("QB", "RB", "WR", "TE", "K", "DEF") or not d.get("active", True):
                    continue
                slim[pid] = {k: d.get(k) for k in ("full_name", "team", "position", "status", "injury_status", "injury_body_part",
                                                     "injury_notes", "injury_start_date", "practice_participation",
                                                     "practice_description", "depth_chart_order", "depth_chart_position",
                                                     "years_exp", "news_updated")}
            DIR.mkdir(parents=True, exist_ok=True)
            p.write_text(json.dumps(slim))
        except Exception:
            if not p.exists():
                raise
    return json.loads(p.read_text())


_CSV_CACHE: dict = {}


def _csv(tag: str, fname: str) -> list[dict]:
    p = DIR / fname
    hit = _CSV_CACHE.get(fname)
    if hit and p.exists() and hit[0] == p.stat().st_mtime and _fresh(p):
        return hit[1]
    if not _fresh(p):
        try:
            txt = _get(f"{NFLVERSE}/{tag}/{fname}").text
            DIR.mkdir(parents=True, exist_ok=True)
            p.write_text(txt)
        except Exception:
            if not p.exists():
                return []
    rows = list(csv.DictReader(io.StringIO(p.read_text())))
    _CSV_CACHE[fname] = (p.stat().st_mtime, rows)
    return rows


def snap_rows() -> list[dict]:
    return _csv("snap_counts", f"snap_counts_{season()}.csv")


def usage_rows() -> list[dict]:
    s = season()
    rows = _csv("stats_player", f"stats_player_week_{s}.csv")
    if not rows:
        rows = _csv("player_stats", f"player_stats_{s}.csv")
    return rows


def _f(x) -> float | None:
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def player_report(name: str, team: str = "", weeks: int = 4) -> dict:
    """Snap %, usage and injury/practice status for one player (last `weeks` games)."""
    key = norm(name)
    team = (team or "").upper()
    out: dict = {"name": name, "team": team}
    try:
        sp = [d for d in sleeper_players().values() if norm(d.get("full_name") or "") == key]
        if team and len(sp) > 1:
            sp = [d for d in sp if (d.get("team") or "") == team] or sp
        if sp:
            d = sp[0]
            out["injury"] = {"status": d.get("injury_status") or "healthy", "body_part": d.get("injury_body_part"),
                             "notes": d.get("injury_notes"), "practice": d.get("practice_participation"),
                             "practice_detail": d.get("practice_description"), "roster_status": d.get("status")}
            out["depth_chart"] = f"{d.get('depth_chart_position') or ''}{d.get('depth_chart_order') or ''}" or None
            out["team"] = out["team"] or d.get("team")
    except Exception as e:
        out["injury_error"] = str(e)[:120]
    snaps = [r for r in snap_rows() if norm(r.get("player", "")) == key and r.get("game_type", "REG") in ("REG", "POST")]
    snaps.sort(key=lambda r: int(r.get("week") or 0))
    out["snap_pct_by_week"] = [{"week": int(r["week"]), "opp": r.get("opponent"), "pct": round((_f(r.get("offense_pct")) or 0) * 100)}
                               for r in snaps[-weeks:]]
    use = []
    for r in usage_rows():
        nm = r.get("player_display_name") or r.get("player_name") or ""
        if norm(nm) == key and (r.get("season_type", "REG") in ("REG", "POST")):
            use.append(r)
    use.sort(key=lambda r: int(r.get("week") or 0))
    out["usage_by_week"] = [{"week": int(r["week"]), "targets": _f(r.get("targets")), "target_share": _f(r.get("target_share")),
                             "receptions": _f(r.get("receptions")), "carries": _f(r.get("carries")),
                             "rush_yds": _f(r.get("rushing_yards")), "rec_yds": _f(r.get("receiving_yards")),
                             "tds": (_f(r.get("rushing_tds")) or 0) + (_f(r.get("receiving_tds")) or 0) + (_f(r.get("passing_tds")) or 0)}
                            for r in use[-weeks:]]
    pcts = [w["pct"] for w in out["snap_pct_by_week"]]
    if pcts:
        out["snap_trend"] = ("rising" if len(pcts) > 1 and pcts[-1] > pcts[0] + 8 else
                             "falling" if len(pcts) > 1 and pcts[-1] < pcts[0] - 8 else "steady") + f" (avg {round(sum(pcts) / len(pcts))}%)"
    if not snaps and not use:
        out["data_note"] = "No snap/usage rows found for this name this season (rookie with no games, or the name differs)."
    return out


def sleeper_id(name: str, team: str = "") -> str | None:
    key, team = norm(name), (team or "").upper()
    try:
        hits = [(pid, d) for pid, d in sleeper_players().items() if norm(d.get("full_name") or "") == key]
    except Exception:
        return None
    if team and len(hits) > 1:
        hits = [h for h in hits if (h[1].get("team") or "") == team] or hits
    return hits[0][0] if hits else None


def headshot(name: str, team: str = "", position: str = "") -> str | None:
    if position == "DEF":
        return f"https://sleepercdn.com/images/team_logos/nfl/{(team or '').lower()}.png" if team else None
    pid = sleeper_id(name, team)
    return f"https://sleepercdn.com/content/nfl/players/thumb/{pid}.jpg" if pid else None


def projections(week: int, scoring: str = "ppr") -> dict:
    """Sleeper's weekly projections: normalized name -> projected points for the league's scoring
    (ppr / half / std). Display only — the agent itself decides on snaps, usage, matchups and injuries."""
    p = DIR / f"proj_{season()}_{int(week)}.json"
    if not (p.exists() and time.time() - p.stat().st_mtime < 3 * 3600):
        try:
            url = (f"https://api.sleeper.com/projections/nfl/{season()}/{int(week)}?season_type=regular"
                   + "".join(f"&position[]={x}" for x in ("QB", "RB", "WR", "TE", "K", "DEF")))
            raw = _get(url).json()
            DIR.mkdir(parents=True, exist_ok=True)
            p.write_text(json.dumps(raw))
        except Exception:
            if not p.exists():
                return {}
    try:
        raw = json.loads(p.read_text())
    except Exception:
        return {}
    field = {"ppr": "pts_ppr", "half": "pts_half_ppr", "std": "pts_std"}.get(scoring, "pts_ppr")
    out = {}
    for r in raw if isinstance(raw, list) else []:
        pl, st = r.get("player") or {}, r.get("stats") or {}
        if st.get(field) is None:
            continue
        if (pl.get("position") or r.get("position")) == "DEF":
            k = "def:" + (r.get("team") or pl.get("team") or "").upper()
        else:
            k = norm(f"{pl.get('first_name', '')} {pl.get('last_name', '')}")
        out[k] = round(float(st[field]), 1)
        out.setdefault("_opp:" + k, r.get("opponent"))
    return out

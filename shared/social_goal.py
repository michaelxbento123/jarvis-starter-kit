"""__OWNER__'s goal for the social page (Oct 17 2026): at least 10,000 followers and 100,000 views per month
(rolling 30 days) — as fast as possible. (These match TikTok's Creator Rewards entry requirements.)

status() measures progress from real data: views per platform from the posted videos' stats (last 30 days),
followers from Zernio's connected-account info (TikTok) and the YouTube Data API (subscribers). A daily
snapshot goes to data/social_goal_history.jsonl so the pace and an honest projected date can be shown.
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HIST = ROOT / "data" / "social_goal_history.jsonl"
CACHE = ROOT / "data" / "social_goal.json"
def _goal_num(key, default):
    try:
        return int(float(__import__("shared.kit", fromlist=["x"]).personal("social_media_manager", key, default) or default))
    except (TypeError, ValueError):
        return default


GOAL = {"followers": _goal_num("goal_followers", 10000), "views_30d": _goal_num("goal_views", 100000)}   # from setup


def _find_followers(obj) -> int | None:
    if isinstance(obj, dict):
        for k, v in obj.items():
            kl = k.lower().replace("_", "")
            if kl in ("followers", "followerscount", "followercount", "fans", "fanscount", "subscribercount", "subscribers") \
                    and isinstance(v, (int, float)) and not isinstance(v, bool):
                return int(v)
        for v in obj.values():
            r = _find_followers(v)
            if r is not None:
                return r
    elif isinstance(obj, list):
        for v in obj:
            r = _find_followers(v)
            if r is not None:
                return r
    return None


def _zernio_followers() -> dict:
    out = {"tiktok": None, "youtube": None}
    try:
        from shared.clients import zernio
        accs = zernio.accounts()
        try:   # numbers only (never tokens)
            def _nums(o, pre=""):
                r = {}
                if isinstance(o, dict):
                    for k, v in o.items():
                        r.update(_nums(v, f"{pre}{k}."))
                elif isinstance(o, list):
                    for i, v in enumerate(o[:5]):
                        r.update(_nums(v, f"{pre}{i}."))
                elif isinstance(o, (int, float)) and not isinstance(o, bool):
                    r[pre.rstrip(".")] = o
                return r
            (ROOT / "data" / "zernio_account_numbers.json").write_text(json.dumps({p: _nums(a) for p, a in accs.items()}, indent=1))
        except Exception:
            pass
        for p in out:
            if p in accs:
                out[p] = _find_followers(accs[p])
    except Exception:
        pass
    return out


def followers() -> dict:
    """Oct 22: official numbers first — TikTok's own API (follower_count) and the YouTube Data API (subscriberCount).
    Zernio's profile numbers lag (it showed 0 followers and 29 videos while TikTok had 1 follower and 35 videos), so
    they're only a fallback. The result is saved in data/social_followers.json for the dashboard."""
    out = {"tiktok": None, "youtube": None}
    src = {"tiktok": None, "youtube": None}
    try:
        from shared import tiktok_official as _to
        if _to.connected():
            fc = _to.account().get("follower_count")
            if fc is not None:
                out["tiktok"], src["tiktok"] = int(fc), "TikTok (official)"
    except Exception:
        pass
    try:   # YouTube: find our channel from any posted video, then its public subscriber count
        from shared import video_studio as vs
        vid = None
        for d in vs.drafts("posted"):
            u = (((d.get("live") or {}).get("youtube") or {}).get("url")) or ""
            m = re.search(r"(?:v=|shorts/|youtu\.be/)([\w-]{11})", u)
            if m:
                vid = m.group(1)
                break
        if vid:
            ch = vs._yt("videos", {"part": "snippet", "id": vid})["items"][0]["snippet"]["channelId"]
            st = vs._yt("channels", {"part": "statistics", "id": ch})["items"][0]["statistics"]
            out["youtube"], src["youtube"] = int(st.get("subscriberCount", 0)), "YouTube Data API"
    except Exception:
        pass
    if out["tiktok"] is None or out["youtube"] is None:
        z = _zernio_followers()
        for p in out:
            if out[p] is None and z.get(p) is not None:
                out[p], src[p] = z[p], "Zernio (may lag)"
    try:
        (ROOT / "data" / "social_followers.json").write_text(json.dumps(
            {**out, "source": src, "updated": time.strftime("%Y-%m-%d %H:%M")}, indent=1))
    except Exception:
        pass
    return out


def views(days: int = 30) -> dict:
    """Views of videos posted in the last N days, from TikTok's / YouTube's own numbers (platform_videos.json);
    falls back to the drafts' stats if that file isn't there (Oct 22)."""
    cutoff = time.time() - days * 86400
    try:
        pv = json.loads((ROOT / "data" / "platform_videos.json").read_text())
        tot = {"tiktok": 0, "youtube": 0}
        for p in tot:
            for v in (pv.get(p) or {}).get("videos") or []:
                c = v.get("created")
                if str(c).isdigit():
                    ts = int(c)
                else:                                   # Oct 24: exact time (YouTube gives UTC "…Z"), not just the date
                    from datetime import datetime as _dt
                    ts = _dt.fromisoformat(str(c).replace("Z", "+00:00")).timestamp()
                if ts >= cutoff:
                    tot[p] += int(v.get("views") or 0)
        return tot
    except Exception:
        pass
    from shared import video_studio as vs
    cut = time.strftime("%Y-%m-%d", time.localtime(cutoff))
    tot = {"tiktok": 0, "youtube": 0}
    for d in vs.drafts("posted"):
        if (d.get("posted") or "")[:10] < cut:
            continue
        pl = ((d.get("stats") or {}).get("platforms") or {})
        for p in tot:
            tot[p] += int((pl.get(p) or {}).get("views") or 0)
    return tot


def status(refresh: bool = True) -> dict:
    if not refresh:
        try:
            return json.loads(CACHE.read_text())
        except Exception:
            pass
    f, v30, v7 = followers(), views(30), views(7)
    best_f = max([x for x in f.values() if x is not None], default=None)
    best_v = max(v30.values())
    pace_30 = max(v7.values()) * 30 / 7
    out = {
        "updated": time.strftime("%Y-%m-%d %H:%M"), "goal": GOAL,
        "followers": f, "views_last_30_days": v30, "views_last_7_days": v7,
        "progress": {"followers_pct": round(100 * best_f / GOAL["followers"], 1) if best_f is not None else None,
                     "views_pct": round(100 * best_v / GOAL["views_30d"], 1)},
        "views_pace_per_30_days": round(pace_30),
        "views_per_day_needed": round(GOAL["views_30d"] / 30),
        "note": ("Views counted per platform from posted videos (the goal is per platform — TikTok counts TikTok views only). "
                 "Followers: TikTok from the connected account, YouTube subscribers from YouTube." +
                 ("" if best_f is not None else " Follower counts aren't available from the connected accounts yet.")),
    }
    hist = []
    try:
        hist = [json.loads(l) for l in HIST.read_text().splitlines()[-60:]]
    except Exception:
        pass
    today = time.strftime("%Y-%m-%d")
    if not hist or hist[-1].get("date") != today:
        HIST.parent.mkdir(exist_ok=True)
        with open(HIST, "a") as fh:
            fh.write(json.dumps({"date": today, "followers": f, "views_30d": v30}) + "\n")
        hist.append({"date": today, "followers": f, "views_30d": v30})
    # follower growth per day over the history we have
    tk = [(h["date"], (h.get("followers") or {}).get("tiktok")) for h in hist if (h.get("followers") or {}).get("tiktok") is not None]
    if len(tk) >= 2:
        from datetime import date
        d0, f0 = tk[0]
        d1, f1 = tk[-1]
        days = max(1, (date.fromisoformat(d1) - date.fromisoformat(d0)).days)
        per_day = (f1 - f0) / days
        out["tiktok_followers_per_day"] = round(per_day, 1)
        if per_day > 0:
            out["tiktok_followers_goal_in_days"] = round((GOAL["followers"] - f1) / per_day)
    CACHE.write_text(json.dumps(out, indent=1))
    return out


def summary_line() -> str:
    s = status(refresh=False) or {}
    if not s.get("goal"):
        return f"Goal: {GOAL['followers']:,} followers and {GOAL['views_30d']:,} views a month — tracking starts with the next stats refresh."
    f = s.get("followers") or {}
    v = s.get("views_last_30_days") or {}
    ft = f"TikTok {f['tiktok']:,}" if f.get("tiktok") is not None else "TikTok —"
    fy = f"YouTube {f['youtube']:,}" if f.get("youtube") is not None else "YouTube —"
    return (f"Goal 10k followers / 100k views a month: followers {ft}, {fy} · views (30 days) TikTok {v.get('tiktok', 0):,}, "
            f"YouTube {v.get('youtube', 0):,} · current pace {s.get('views_pace_per_30_days', 0):,}/month")

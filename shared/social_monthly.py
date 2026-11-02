"""Month-by-month views and followers for the social page on TikTok and YouTube (Oct 22, 2026).

Every stats refresh (every 30 minutes) records today's totals in data/social_monthly.json:
  total views on each platform (sum of every video's exact view count from the official TikTok API and the YouTube
  Data API, data/platform_videos.json) and the follower / subscriber count on each platform.
A month's VIEWS = total at the end of the month minus the total at the end of the month before (0 before the page
started on Oct 14, 2026). FOLLOWERS = the count at the end of the month, and how many were gained that month.
The current month is "so far". Numbers are only ever read from the platforms — never estimated.
"""
from __future__ import annotations

import json
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FILE = ROOT / "data" / "social_monthly.json"
VIDEOS = ROOT / "data" / "platform_videos.json"
PLATFORMS = ("tiktok", "youtube")


def _j(p: Path, default):
    try:
        return json.loads(p.read_text())
    except Exception:
        return default


def _totals() -> dict:
    d = _j(VIDEOS, {})
    out = {}
    for p in PLATFORMS:
        vids = (d.get(p) or {}).get("videos") or []
        out[p] = {"views": sum(int(v.get("views") or 0) for v in vids), "videos": len(vids)}
    return out


def _first_month() -> str | None:
    d = _j(VIDEOS, {})
    months = []
    for p in PLATFORMS:
        for v in (d.get(p) or {}).get("videos") or []:
            c = v.get("created")
            try:
                if isinstance(c, (int, float)) or (isinstance(c, str) and c.isdigit()):
                    months.append(time.strftime("%Y-%m", time.localtime(int(c))))
                elif c:
                    months.append(str(c)[:7])
            except Exception:
                pass
    return min(months) if months else None


def record(followers: dict | None = None) -> dict:
    """Saves today's totals (one entry per day; the latest refresh of the day wins)."""
    data = _j(FILE, {"days": {}})
    today = time.strftime("%Y-%m-%d")
    t = _totals()
    prev = data["days"].get(today, {})
    row = {"at": time.strftime("%H:%M")}
    for p in PLATFORMS:
        row[f"{p}_views"] = t[p]["views"]
        row[f"{p}_videos"] = t[p]["videos"]
        f = (followers or {}).get(p)
        row[f"{p}_followers"] = f if f is not None else prev.get(f"{p}_followers")
    data["days"][today] = row
    data["first_month"] = data.get("first_month") or _first_month()
    FILE.parent.mkdir(exist_ok=True)
    FILE.write_text(json.dumps(data, indent=1))
    return row


def months() -> dict:
    data = _j(FILE, {"days": {}})
    days = sorted(data.get("days", {}).items())
    if not days:
        return {"months": [], "note": "Starts filling in with the next stats refresh (every 30 minutes)."}
    first = data.get("first_month") or days[0][0][:7]
    by_month: dict[str, dict] = {}
    for d, row in days:
        by_month[d[:7]] = row          # the last day recorded in each month
    keys = sorted(by_month)
    out, prev = [], None
    this_month = time.strftime("%Y-%m")
    for m in keys:
        end = by_month[m]
        row = {"month": m, "label": datetime.strptime(m, "%Y-%m").strftime("%b %Y"), "so_far": m == this_month,
               "views": {}, "followers": {}, "followers_gained": {}, "videos": {}}
        for p in PLATFORMS:
            v_end = end.get(f"{p}_views") or 0
            if prev is not None:
                v_start = prev.get(f"{p}_views") or 0
            else:
                v_start = 0 if m <= first else None      # page started this month → every view is this month's
            row["views"][p] = (v_end - v_start) if v_start is not None else None
            f_end = end.get(f"{p}_followers")
            f_start = (prev or {}).get(f"{p}_followers") if prev is not None else (0 if m <= first else None)
            row["followers"][p] = f_end
            row["followers_gained"][p] = (f_end - f_start) if (f_end is not None and f_start is not None) else None
            row["videos"][p] = end.get(f"{p}_videos")
        out.append(row)
        prev = end
    return {"months": out, "updated": f"{days[-1][0]} {days[-1][1].get('at', '')}",
            "note": "Views = views gained that month (official TikTok and YouTube numbers). Followers = the count at the end of the month."}

"""Jarvis's manager board: a compact, always-current picture of the whole team, rebuilt from the real
records (never from memory or guesses) and handed to Jarvis with every message __OWNER__ sends.

Covers, per agent: what it's doing right now, what it finished today (with results), what's coming up,
plus everything waiting on __OWNER__, system problems, recent videos and their live status, and the last
property scan. Cached for 20 seconds so it's cheap.
"""
from __future__ import annotations

import time

_cache: dict = {"at": 0.0, "text": ""}


def _cut(s: str, n: int) -> str:
    s = " ".join(str(s or "").split())
    return s if len(s) <= n else s[: n - 1] + "…"


def build() -> str:
    from bridge.jarvis_bridge import routes_agents as ra
    t = ra._team_overview()
    lines = [f"TEAM BOARD (live from Jarvis's records, {time.strftime('%-I:%M %p')})"]

    lines.append("Right now:")
    for r in t["now"]:
        lines.append(f"- {r['agent']}: " + (f"WORKING — {_cut(r['what'], 160)}" if r["working"] else "idle"))

    lines.append("Done today:")
    for r in t["today"]:
        if not r["items"]:
            lines.append(f"- {r['agent']}: nothing yet today")
            continue
        last = r["items"][-6:]
        parts = []
        for i in last:
            p = f"{i['time']} {_cut(i['what'], 90)}"
            if i.get("result"):
                p += f" → {_cut(i['result'], 120)}"
            parts.append(p)
        more = f" (+{len(r['items']) - len(last)} earlier)" if len(r["items"]) > len(last) else ""
        lines.append(f"- {r['agent']} ({len(r['items'])} today{more}): " + " | ".join(parts))

    try:
        from shared import video_studio as vs
        names = {"tiktok": "TikTok", "youtube": "YouTube"}
        # Oct 24: exact counts per day (__OWNER__'s local time), so Jarvis never has to count a list himself
        from datetime import date as _d, timedelta as _td
        _today = _d.today()
        _all = vs.drafts("posted")
        for _label, _day in (("today", _today), ("yesterday", _today - _td(days=1))):
            _key = _day.isoformat()
            _ps = sorted((x for x in _all if (x.get("posted") or "").startswith(_key)), key=lambda x: x.get("posted") or "")
            _live = {k: sum(1 for x in _ps if ((x.get("live") or {}).get(k) or {}).get("status") in ("published", "posted", "live") or ((x.get("live") or {}).get(k) or {}).get("url"))
                     for k in ("tiktok", "youtube")}
            lines.append(f"VIDEOS POSTED {_label.upper()} ({_day.strftime('%a %b %-d')}, __OWNER__'s time): EXACTLY {len(_ps)}"
                         + (f" — {_live['tiktok']} confirmed live on TikTok, {_live['youtube']} on YouTube" if _ps else "")
                         + (": " + "; ".join(f"{x['posted'][11:16]} “{x.get('title')}”" for x in _ps) if _ps else ""))
        rec = vs.recent_posts(36)
        if rec:
            rec = sorted(rec, key=lambda r: r.get("posted") or "")
            lines.append("Videos posted (last 36h, oldest first — use the EXACT counts above for 'how many today/yesterday'): " + "; ".join(
                f"“{r['title']}” at {r['posted'][5:16]}" + (" — live on " + " & ".join(names.get(k, k) for k, v in r["live"].items()
                                                                                       if v.get("url") or v.get("status") == "published")
                                                             if r.get("live") else " — confirming it went live")
                for r in rec))
        sched = vs.scheduled_posts()[:4]
        if sched:
            lines.append("Scheduled posts: " + "; ".join(f"“{v['title']}” {v.get('posts_at')}" for v in sched))
        pend = vs.drafts("pending_review")
        if pend:
            lines.append(f"Videos waiting for __OWNER__'s review: {len(pend)} — " + "; ".join(f"“{d.get('title')}”" for d in pend[:4]))
    except Exception:
        pass

    sc = ra._json(ra.DATA / "property_scan" / "last_scan.json", {})
    if sc:
        lines.append(f"Last property scan {sc.get('finished')}: {len(sc.get('added', []))} added"
                     + (f"; {len(sc.get('rows_not_added') or sc.get('found_not_added') or [])} found but NOT added (the Lead Tracker was open)"
                        if sc.get("rows_not_added") or sc.get("found_not_added") else ""))

    try:
        needs = ra.needs_you_items()
        lines.append(f"Waiting on __OWNER__ ({len(needs)}): " + ("; ".join(_cut(n["text"], 110) for n in needs[:8]) if needs else "nothing"))
    except Exception:
        pass
    try:
        from shared import health
        h = health.check()
        lines.append("System health: " + h["summary"] + ("" if h["status"] == "ok" else " " + " ".join(_cut(i["text"], 140) for i in h["items"][:4])))
    except Exception:
        pass

    if t["later"]:
        lines.append("Later today: " + "; ".join(f"{r['time']} {r['agent']}: {r['what']}" for r in t["later"][:6]))
    return "\n".join(lines)


def board() -> str:
    if time.time() - _cache["at"] > 20:
        try:
            _cache["text"] = build()
        except Exception as e:
            _cache["text"] = f"(team board unavailable: {type(e).__name__})"
        _cache["at"] = time.time()
    return _cache["text"]

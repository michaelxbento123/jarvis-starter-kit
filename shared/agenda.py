"""The team calendar: when each agent works and on what — plus tasks __OWNER__ (or Jarvis, at his request) adds.

Two kinds of entries:
  * routine — Jarvis's built-in schedule (morning drafts, posting slots, trading sessions, fantasy checks...).
    Read live from the same settings the scheduler uses, so the calendar never drifts from reality.
  * task — something __OWNER__ added: what to do, which agent does it, when, and how often. At that time the
    scheduler hands it to that agent (or, for "me", shows it as a reminder in Needs you), and the result is
    saved on the entry. Agents still follow all of __OWNER__'s rules — a task can't make one do something it
    isn't allowed to do (send email, post without approval, trade real money...).
"""
from __future__ import annotations

import json
import re
import time
import uuid
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TASKS = ROOT / "data" / "agenda_tasks.json"

AGENT_NAMES = {
    "executive_assistant": "Coordinator", "ads_strategist": "Ads Strategist", "social_media_manager": "Social Media Manager",
    "real_estate_analyst": "Real Estate Analyst", "swing_trader": "Stockbroker",
    "documentor": "Documenter", "career_agent": "Career Agent", "fantasy_football": "Fantasy Football", "jarvis": "Jarvis (whole team)", "me": "Me (reminder)",
}
REPEATS = ("none", "daily", "weekdays", "weekly", "monthly")


# ---------------- __OWNER__'s tasks ----------------

def _load() -> list[dict]:
    try:
        return json.loads(TASKS.read_text())
    except Exception:
        return []


def _save(rows: list[dict]) -> None:
    TASKS.parent.mkdir(exist_ok=True)
    tmp = TASKS.with_suffix(".tmp")
    tmp.write_text(json.dumps(rows, indent=1))
    tmp.replace(TASKS)


def parse_when(s: str) -> datetime:
    s = (s or "").strip().replace("T", " ")
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            return datetime.strptime(s[:19] if fmt.endswith("%S") else s[:16] if "%H" in fmt else s[:10], fmt)
        except ValueError:
            continue
    raise ValueError("Give the date and time like 2026-10-23 15:00.")


def add_task(title: str, agent: str, when: str, repeat: str = "none", added_by: str = "__OWNER__") -> dict:
    title = re.sub(r"\s+", " ", title or "").strip()
    if not title:
        raise ValueError("Type what needs to be done.")
    if agent not in AGENT_NAMES:
        raise ValueError(f"Pick who does it: {', '.join(AGENT_NAMES.values())}.")
    if repeat not in REPEATS:
        repeat = "none"
    dt = parse_when(when)
    if dt < datetime.now() - timedelta(minutes=2) and repeat == "none":
        raise ValueError("That time has already passed — pick a time in the future.")
    row = {"id": uuid.uuid4().hex[:8], "title": title[:500], "agent": agent, "when": dt.strftime("%Y-%m-%d %H:%M"),
           "repeat": repeat, "status": "scheduled", "added_by": added_by, "added": time.strftime("%Y-%m-%d %H:%M"),
           "runs": []}
    rows = _load()
    rows.append(row)
    _save(rows)
    return row


def update_task(tid: str, **changes) -> dict:
    rows = _load()
    for r in rows:
        if r["id"] == tid:
            if "title" in changes and changes["title"]:
                r["title"] = str(changes["title"])[:500]
            if changes.get("agent") in AGENT_NAMES:
                r["agent"] = changes["agent"]
            if changes.get("when"):
                r["when"] = parse_when(changes["when"]).strftime("%Y-%m-%d %H:%M")
                r["status"] = "scheduled"
            if changes.get("repeat") in REPEATS:
                r["repeat"] = changes["repeat"]
            if changes.get("status") in ("done", "scheduled"):
                r["status"] = changes["status"]
            _save(rows)
            return r
    raise ValueError("That task isn't on the calendar any more.")


def remove_task(tid: str) -> bool:
    rows = _load()
    keep = [r for r in rows if r["id"] != tid]
    _save(keep)
    return len(keep) != len(rows)


def tasks() -> list[dict]:
    return _load()


def _next_time(dt: datetime, repeat: str) -> datetime | None:
    if repeat == "daily":
        return dt + timedelta(days=1)
    if repeat == "weekdays":
        n = dt + timedelta(days=1)
        while n.weekday() >= 5:
            n += timedelta(days=1)
        return n
    if repeat == "weekly":
        return dt + timedelta(days=7)
    if repeat == "monthly":
        m = dt.month % 12 + 1
        y = dt.year + (dt.month == 12)
        d = min(dt.day, 28 if m == 2 else 30 if m in (4, 6, 9, 11) else 31)
        return dt.replace(year=y, month=m, day=d)
    return None


def due_tasks() -> list[dict]:
    now = datetime.now()
    return [r for r in _load() if r["status"] == "scheduled" and parse_when(r["when"]) <= now]


def record_run(tid: str, ok: bool, result: str) -> dict | None:
    """After a task ran: keep the result; repeating tasks move to their next time."""
    rows = _load()
    for r in rows:
        if r["id"] != tid:
            continue
        r.setdefault("runs", []).append({"at": time.strftime("%Y-%m-%d %H:%M"), "ok": ok, "result": (result or "")[:3000]})
        r["runs"] = r["runs"][-10:]
        nxt = _next_time(parse_when(r["when"]), r.get("repeat", "none"))
        if nxt:
            while nxt <= datetime.now():
                nxt = _next_time(nxt, r["repeat"])
            r["when"] = nxt.strftime("%Y-%m-%d %H:%M")
            r["status"] = "scheduled"
        else:
            r["status"] = "done" if ok else "failed"
        _save(rows)
        return r
    return None


def mark_reminder_shown(tid: str) -> None:
    rows = _load()
    for r in rows:
        if r["id"] == tid:
            r["status"] = "reminding"
    _save(rows)


def _occurrences(r: dict, start: datetime, end: datetime) -> list[datetime]:
    dt = parse_when(r["when"])
    out = []
    if r.get("repeat", "none") == "none" or r["status"] != "scheduled":
        return [dt] if start <= dt < end else []
    while dt < end and len(out) < 60:
        if dt >= start:
            out.append(dt)
        dt = _next_time(dt, r["repeat"])
    return out


# ---------------- routine schedule (mirrors the scheduler + Hermes jobs) ----------------

HERMES_JOBS = __import__("shared.kit", fromlist=["x"]).hermes_home() / "cron" / "jobs.json"
JOB_AGENT = {"morning briefing": ("jarvis", "Morning briefing — every agent reports to Jarvis"),
             "video drafts": ("social_media_manager", "Make today's video drafts for your review"),
             "weekly summary": ("documentor", "Weekly summary of the team's work"),
             "monthly owner reports": ("ads_strategist", "Monthly owner reports (sent to you only)"),
             "weekly ads deep dive": ("ads_strategist", "Weekly ads deep dive"),
             "market study": ("swing_trader", "Study session: news, its trades, a strategy topic"),
             "property hunt": ("real_estate_analyst", "Daily property hunt: new off-market leads")}


def _cron_match(expr: str, d: datetime) -> bool:
    try:
        mi, hr, dom, mon, dow = expr.split()[:5]
    except ValueError:
        return False

    def ok(field: str, v: int) -> bool:
        if field == "*":
            return True
        for part in field.split(","):
            step = 1
            if "/" in part:
                part, s = part.split("/")
                step = int(s)
            if part in ("*", ""):
                lo, hi = 0, 59
            elif "-" in part:
                lo, hi = map(int, part.split("-"))
            else:
                lo = hi = int(part)
            if lo <= v <= hi and (v - lo) % step == 0:
                return True
        return False
    cron_dow = (d.weekday() + 1) % 7      # cron: 0 = Sunday
    return ok(mi, d.minute) and ok(hr, d.hour) and ok(dom, d.day) and ok(mon, d.month) and (ok(dow, cron_dow) or (dow == "7" and cron_dow == 0))


def _hermes_jobs(day: date) -> list[dict]:
    try:
        jobs = json.loads(HERMES_JOBS.read_text()).get("jobs", [])
    except Exception:
        return []
    out = []
    for j in jobs:
        if not j.get("enabled", True):
            continue
        expr = (j.get("schedule") or {}).get("expr") or ""
        name = (j.get("name") or "").lower().replace("jarvis ", "")
        agent, title = JOB_AGENT.get(name, ("jarvis", j.get("name") or "Scheduled job"))
        hrs = expr.split()[1] if len(expr.split()) > 1 else ""
        mins = expr.split()[0] if expr else ""
        if not (mins.isdigit() and all(h.isdigit() for h in hrs.split(","))):
            continue
        for h in hrs.split(","):
            t = datetime(day.year, day.month, day.day, int(h), int(mins))
            if _cron_match(expr, t):
                if name == "video drafts":   # shows whether the morning will make videos or skip (ready ones fill the day)
                    try:
                        from shared import video_studio as vs
                        free = vs.open_slots_on(day)
                        if free == 0:
                            title = "No new videos today — ready videos already fill all 6 posting times"
                        elif free < len(vs.post_slots()):
                            title = f"Make {free} new video{'s' if free != 1 else ''} (ready videos fill the other posting times)"
                    except Exception:
                        pass
                out.append({"time": t, "agent": agent, "title": title, "rid": "job:" + name})
    return out


def _routines(day: date) -> list[dict]:
    wd = day.weekday()
    at = lambda h, m: datetime(day.year, day.month, day.day, h, m)
    ev = [{"time": at(3, 15), "agent": "documentor", "title": "Nightly save point of Jarvis's code", "rid": "backup"},
          {"time": at(5, 30), "agent": "social_media_manager", "title": "Rank today's best categories (top videos online + our exact TikTok/YouTube views)", "rid": "growth_rank"},
          {"time": at(7, 15), "agent": "career_agent", "title": "Search LinkedIn for new jobs (the roles and places from setup)", "rid": "jobs_hunt"},
          {"time": at(6, 45), "agent": "executive_assistant", "title": "Check local games under your price limit (Fri nights + weekends)", "rid": "tickets"},
          {"time": at(7, 0), "agent": "social_media_manager", "title": "Check progress toward 10,000 followers / 100,000 views", "rid": "goal_check"},
          {"time": at(7, 0), "agent": "executive_assistant", "title": "All day: urgent-email alerts every 10 min, inbox tidy every hour", "all_day": True, "rid": "email"}]
    if wd == 0:
        ev.append({"time": at(7, 45), "agent": "social_media_manager", "title": "Weekly growth report + what competitors are doing", "rid": "growth_weekly"})
    try:
        from shared import storage
        if storage.schedule().get("next_cleanup") == day.isoformat():
            ev.append({"time": at(3, 0), "agent": "documentor", "title": "Storage cleanup: remove old video files from this Mac (never TikTok/YouTube)", "rid": "storage_cleanup"})
    except Exception:
        pass
    if wd < 5:
        try:
            from shared import trading_rules as _tr
            closed = day.isoformat() in _tr.NYSE_HOLIDAYS
            early = day.isoformat() in _tr.NYSE_EARLY_CLOSE
        except Exception:
            closed = early = False
        if closed:
            ev.append({"time": at(9, 30), "agent": "swing_trader", "title": "Stock market closed (holiday) — no stock trading", "all_day": True})
        else:
            try:
                from shared import market_weekend as _mw2
                for h, m, kind, title in _mw2.WEEKDAY_OFFHOURS:
                    ev.append({"time": at(h, m), "agent": "swing_trader", "title": title, "rid": f"wk_{kind}_swing_trader"})
            except Exception:
                pass
            ev.append({"time": at(9, 30), "agent": "swing_trader", "all_day": True, "rid": "market_day",
                       "title": ("Trading all day (practice money): price watch every minute fills its standing orders + checks stops; "
                                 "AI trading session every 30 min" + (" — 1pm early close" if early else ""))})
            for h, m, t in [(9, 40, "Opening trading session: plan the day + trade"),
                            *([(12, 30, "Closing session (1pm early close): close day trades")] if early else
                              [(15, 45, "Closing session: close day trades, recap")])]:
                ev.append({"time": at(h, m), "agent": "swing_trader", "title": t, "rid": f"market_{h:02d}{m:02d}"})
            for h, m, t in []:   # Long-Term Investor removed Oct 22
                if early and h >= 13:
                    continue
                ev.append({"time": at(h, m), "agent": "market_analyst", "title": t, "rid": f"long_{h:02d}{m:02d}"})
    else:
        ev.append({"time": at(12, 0), "agent": "swing_trader", "title": "Practice trading session (crypto)", "rid": "market_crypto"})
        try:
            from shared import market_weekend as _mw
            for wdx, h, m, kind, title, ag in _mw.SESSIONS:
                if wdx == wd:
                    ev.append({"time": at(h, m), "agent": ag, "title": title, "rid": f"wk_{kind}_{ag}"})
        except Exception:
            pass
    md = day.strftime("%m-%d")
    try:
        from shared import agent_state
        ff_awake = not agent_state.asleep("fantasy_football")
    except Exception:
        ff_awake = True
    if ff_awake and (md >= "09-01" or md <= "01-10"):
        ff = {1: (19, 0, "Waiver check: pickups who could start or are worth stashing"),
              2: (12, 0, "Free-agent check after claims process"),
              3: (16, 0, "Lineup check before Thursday night"),
              6: (11, 35, "Final check: inactives and last-minute lineup changes")}
        if wd in ff:
            h, m, t = ff[wd]
            ev.append({"time": at(h, m), "agent": "fantasy_football", "title": t, "rid": "ff"})
    # posting slots, with the video booked for each
    try:
        from shared import video_studio as vs
        booked = {}
        for d in vs.drafts("scheduled"):
            if d.get("post_at"):
                booked[datetime.fromtimestamp(float(d["post_at"])).strftime("%Y-%m-%d %H:%M")] = d.get("title")
        for key, title in booked.items():
            t = datetime.strptime(key, "%Y-%m-%d %H:%M")
            if t.date() == day:
                ev.append({"time": t, "agent": "social_media_manager", "title": f"Post to TikTok + YouTube: “{title}”", "rid": f"post_{t:%H%M}"})
        posted = []
        for d in vs.drafts("posted"):
            try:
                pt = datetime.strptime((d.get("posted") or "")[:16], "%Y-%m-%d %H:%M")
            except ValueError:
                continue
            if pt.date() == day:
                posted.append(pt)
                ev.append({"time": pt, "agent": "social_media_manager", "title": f"Posted to TikTok + YouTube: “{d.get('title')}”"})
        for h, m in vs.post_slots():
            t = at(h, m)
            if any(abs((pt - t).total_seconds()) < 2700 for pt in posted):
                continue
            if t.strftime("%Y-%m-%d %H:%M") not in booked:
                ev.append({"time": t, "agent": "social_media_manager", "title": "Posting time — open (approve a video to fill it)", "empty": True, "rid": f"post_{t:%H%M}"})
    except Exception:
        pass
    return ev + _hermes_jobs(day)


# ---------------- "Skip this day" for built-in jobs (__OWNER__, Oct 22) ----------------
SKIPS = ROOT / "data" / "agenda_skips.json"


def _skips() -> dict:
    try:
        return json.loads(SKIPS.read_text())
    except Exception:
        return {}


def is_skipped(rid: str, day: str | None = None) -> bool:
    """True if __OWNER__ skipped this built-in job on that day (default today). Every job checks this before running."""
    day = day or date.today().isoformat()
    return rid in _skips().get(day, [])


def skip_routine(rid: str, day: str, skip: bool = True) -> dict:
    s = _skips()
    cur = set(s.get(day, []))
    (cur.add if skip else cur.discard)(rid)
    if cur:
        s[day] = sorted(cur)
    else:
        s.pop(day, None)
    today = date.today().isoformat()
    s = {d: v for d, v in s.items() if d >= today}      # forget past days
    SKIPS.parent.mkdir(exist_ok=True)
    SKIPS.write_text(json.dumps(s, indent=1))
    return {"ok": True, "rid": rid, "day": day, "skipped": skip}


def find_routine(text: str, day: str) -> list[dict]:
    """Built-in jobs on that day whose title matches the words (for Jarvis: 'skip the property hunt on Saturday')."""
    t = (text or "").lower()
    want = None
    m = re.search(r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b|\b(\d{1,2}):(\d{2})\b", t)
    if m:
        h = int(m.group(1) or m.group(4)); mi = int(m.group(2) or m.group(5) or 0)
        if m.group(3) == "pm" and h < 12:
            h += 12
        if m.group(3) == "am" and h == 12:
            h = 0
        want = (h, mi)
        t = t[:m.start()] + " " + t[m.end():]
    stop = {"the", "and", "for", "today", "tomorrow", "skip", "job", "session", "time"}
    words = [w for w in re.findall(r"[a-z0-9]+", t) if len(w) > 2 and w not in stop]
    out = []
    for r in _routines(date.fromisoformat(day)):
        if want and (r["time"].hour, r["time"].minute) != want:
            continue
        if r.get("rid") and (words or want) and all(w in r["title"].lower() or w in r["rid"] for w in words):
            out.append({"rid": r["rid"], "title": r["title"], "time": r["time"].strftime("%H:%M"),
                        "agent": AGENT_NAMES.get(r["agent"], r["agent"]), "skipped": is_skipped(r["rid"], day)})
    return out


def calendar(start: str | None = None, days: int = 7) -> dict:
    d0 = date.fromisoformat(start) if start else date.today()
    days = max(1, min(int(days or 7), 31))
    s, e = datetime.combine(d0, datetime.min.time()), datetime.combine(d0 + timedelta(days=days), datetime.min.time())
    now = datetime.now()
    out = []
    for i in range(days):
        for r in _routines(d0 + timedelta(days=i)):
            out.append({"kind": "routine", "rid": r.get("rid"), "skipped": bool(r.get("rid")) and is_skipped(r["rid"], r["time"].date().isoformat()),
                        "start": r["time"].strftime("%Y-%m-%d %H:%M"), "agent": r["agent"],
                        "agent_name": AGENT_NAMES.get(r["agent"], r["agent"]), "title": r["title"],
                        "all_day": bool(r.get("all_day")), "empty": bool(r.get("empty")),
                        "past": r["time"] < now})
    for r in _load():
        last = (r.get("runs") or [None])[-1]
        for dt in _occurrences(r, s, e):
            out.append({"kind": "task", "id": r["id"], "start": dt.strftime("%Y-%m-%d %H:%M"), "agent": r["agent"],
                        "agent_name": AGENT_NAMES.get(r["agent"], r["agent"]), "title": r["title"], "repeat": r.get("repeat", "none"),
                        "status": r["status"] if dt.strftime("%Y-%m-%d %H:%M") == r["when"] else "scheduled",
                        "result": last["result"] if last and r["status"] in ("done", "failed", "reminding") else None,
                        "past": dt < now})
        for run in r.get("runs", []):   # finished runs of repeating tasks stay visible on their day
            rt = datetime.strptime(run["at"], "%Y-%m-%d %H:%M")
            if s <= rt < e and r.get("repeat", "none") != "none":
                out.append({"kind": "task", "id": r["id"], "start": run["at"], "agent": r["agent"],
                            "agent_name": AGENT_NAMES.get(r["agent"], r["agent"]), "title": r["title"], "repeat": r["repeat"],
                            "status": "done" if run["ok"] else "failed", "result": run["result"], "past": True})
    out.sort(key=lambda x: (x["start"], x["kind"] != "task"))
    return {"start": d0.isoformat(), "days": days, "events": out, "agents": AGENT_NAMES, "now": now.strftime("%Y-%m-%d %H:%M")}

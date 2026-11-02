"""System health for the Documenter: catches the quiet failures (Mac asleep, missed or late scheduled jobs,
sign-ins that stopped working, the leads file left open, websites blocking checks, posts that didn't go out)
and says each one plainly with how to fix it. Read-only; used by the dashboard and the 9am briefing."""
from __future__ import annotations

import json
import re
import time
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA, LOGS = ROOT / "data", ROOT / "logs"
JOB_NAMES = {"morning briefing": "9am briefing", "video drafts": "6am video drafts", "weekly summary": "weekly summary",
             "monthly owner reports": "monthly owner reports", "weekly ads deep dive": "weekly ads deep dive",
             "market study": "market study", "property hunt": "Monday property hunt"}


def _j(p: Path, default):
    try:
        return json.loads(p.read_text())
    except Exception:
        return default


def _sleeps(hours: int = 30) -> list[dict]:
    p = DATA / "sleep_log.jsonl"
    if not p.exists():
        return []
    cutoff = (datetime.now() - timedelta(hours=hours)).strftime("%Y-%m-%d %H:%M")
    out = []
    for l in p.read_text().splitlines():
        try:
            d = json.loads(l)
        except Exception:
            continue
        if d.get("to", "") >= cutoff:
            out.append(d)
    return out


def _asleep_at(t: datetime, sleeps: list[dict]) -> dict | None:
    s = t.strftime("%Y-%m-%d %H:%M")
    return next((g for g in sleeps if g["from"] <= s <= g["to"]), None)


def check() -> dict:
    items: list[dict] = []
    now = datetime.now()

    def add(level, area, text, fix="", action=None):
        items.append({"level": level, "area": area, "text": text, "fix": fix, "action": action})

    sleeps = _sleeps()
    for g in sleeps[-3:]:
        add("warn", "Mac", f"Your Mac was asleep or Jarvis was off from {g['from'][11:]} to {g['to'][11:]}"
            + (f" on {g['from'][5:10]}" if g["from"][:10] != now.strftime("%Y-%m-%d") else "") + f" ({g['minutes']} min).",
            "Keep the Mac plugged in with the lid open overnight so the early jobs run on time.")

    # scheduled jobs: failed, overdue, or ran late
    jobs = _j(__import__("shared.kit", fromlist=["x"]).hermes_home() / "cron" / "jobs.json", {})
    jobs = jobs.get("jobs", jobs) if isinstance(jobs, dict) else jobs
    for j in jobs or []:
        if not j.get("enabled", True):
            continue
        nm = JOB_NAMES.get(str(j.get("name", "")).replace("Jarvis ", ""), j.get("name"))
        if j.get("last_status") not in (None, "ok"):
            add("problem", "Schedule", f"The {nm} failed last time: {str(j.get('last_error') or j.get('last_status'))[:160]}",
                "Tell Jarvis to run it again, or ask me to look at it.")
        try:
            nxt = datetime.fromisoformat(j["next_run_at"]).astimezone().replace(tzinfo=None) if j.get("next_run_at") else None
        except Exception:
            nxt = None
        if nxt and now - nxt > timedelta(minutes=20):
            add("problem", "Schedule", f"The {nm} was due at {nxt.strftime('%-I:%M %p')} and hasn't run.",
                "Make sure Jarvis is open and the Mac is awake; it runs as soon as it can.")
        expr = ((j.get("schedule") or {}).get("expr") or "").split()
        if j.get("last_run_at") and len(expr) == 5 and expr[0].isdigit() and expr[1].isdigit():
            try:
                ran = datetime.fromisoformat(j["last_run_at"]).astimezone().replace(tzinfo=None)
            except Exception:
                continue
            due = ran.replace(hour=int(expr[1]), minute=int(expr[0]), second=0, microsecond=0)
            late = (ran - due).total_seconds() / 60
            if 20 < late < 24 * 60 and now - ran < timedelta(hours=30):
                why = " — the Mac was asleep" if _asleep_at(due + timedelta(minutes=1), sleeps) else ""
                add("warn", "Schedule", f"The {nm} ran late: due {due.strftime('%-I:%M %p')}, ran {ran.strftime('%-I:%M %p')}{why}.",
                    "Keep the Mac awake at that time so it runs on schedule.")

    # sign-ins
    try:
        from shared import state_store
        for a in state_store.list_gmail_accounts():
            if a.status != "active":
                add("problem", "Email", f"Gmail {a.email_address} needs reconnecting — Jarvis can't read it.",
                    f"In Terminal: cd <your Jarvis folder> && .venv/bin/python3 scripts/connect_gmail_account.py {a.account_id}")
    except Exception:
        pass
    cal = _j(DATA / "calendar_cache.json", {})
    if cal.get("error"):
        add("problem", "Calendar", f"Apple Calendar couldn't be read: {cal['error'][:140]}", "Ask me to look at it.")

    # Jarvis's background jobs loop (posting has its own loop; this catches everything else freezing)
    lb, hb = _j(DATA / "loop_beat.json", {}), _j(DATA / "heartbeat.json", {})
    if lb.get("last") and hb.get("last") and hb["last"] - lb["last"] > 1800:
        add("problem", "Jarvis", f"Jarvis's background jobs have been stuck for {int((hb['last'] - lb['last']) / 60)} minutes "
            "(briefings, calendar, ads and property checks). Video posting is not affected.",
            "Restart Jarvis: close the Jarvis window and Terminal, then double-click Jarvis on your Desktop.")

    # the Lead Tracker / property scan
    sc = _j(DATA / "property_scan" / "last_scan.json", {})
    if sc.get("rows_not_added") or sc.get("found_not_added"):
        n = len(sc.get("rows_not_added") or sc.get("found_not_added"))
        add("problem", "the Lead Tracker", f"The property scan on {sc.get('finished', '')[5:]} found {n} properties "
            "but couldn't add them because the Lead Tracker was open in Excel.",
            "Close the Lead Tracker in Excel, then click “Add them now”.", "add_found_leads")
    elif sc.get("errors"):
        add("warn", "the Lead Tracker", "Last property scan: " + "; ".join(sc["errors"][:2])[:200])
    fails = [v for v in (sc.get("skipped") or {}).values() if "flood check failed" in str(v)]
    if len(fails) >= 3:
        add("warn", "Property scan", f"{len(fails)} flood-zone checks failed in the last scan (the government map server dropped the connection).",
            "Those properties are checked again on the next scan.")
    mls = _j(DATA / "mls_checks.json", {})
    today = now.strftime("%Y-%m-%d")
    blocked = [v for v in mls.values() if v.get("checked") == today and re.search(r"202|403|rate", str(v.get("why", "")))]
    if blocked:
        add("warn", "Listing checks", "The web search used for “is it listed for sale?” is limiting Jarvis today, so some checks are waiting.",
            "Nothing to do — Jarvis tries again tomorrow.")

    # Google Ads
    daily = _j(DATA / "ads_daily.json", {})
    upd = daily.get("updated")
    if upd:
        try:
            age = (now - datetime.strptime(upd[:16], "%Y-%m-%d %H:%M")).total_seconds() / 60
            if age > 60:
                add("warn", "Google Ads", f"Today's Google Ads numbers haven't refreshed since {upd[11:16]}.",
                    "Usually fixes itself; if it stays, the Google Ads sign-in may need renewing.")
        except Exception:
            pass
    recs = _j(DATA / "ads_recommendations.json", {})
    for acct, a in (recs.get("accounts") or {}).items():
        if a.get("error"):
            add("warn", "Google Ads", f"{a.get('business', acct)}: Google's recommendations couldn't be read ({a['error'][:120]}).")

    # videos
    for p in (ROOT / "social" / "drafts").glob("*/draft.json"):
        d = _j(p, {})
        if d.get("status") == "approved" and d.get("post_error"):
            add("problem", "Videos", f"“{d.get('title')}” couldn't post: {d['post_error'][:140]}", "Ask Jarvis to try posting it again.")
        if d.get("status") == "posted" and d.get("live_final"):
            bad = [k for k, v in (d.get("live") or {}).items() if not (v.get("url") or v.get("status") in ("published", "posted", "live", "completed", "success"))]
            if bad and (d.get("posted") or "") >= (now - timedelta(days=2)).strftime("%Y-%m-%d"):
                add("problem", "Videos", f"“{d.get('title')}” didn't go live on {', '.join(bad)}.", "Ask Jarvis to check the post.")
    try:
        from bridge.jarvis_bridge import video_jobs
        for d in video_jobs._state.get("done", []):
            if d.get("title") is None and time.time() - d.get("at", 0) < 6 * 3600:
                add("problem", "Videos", f"A requested video couldn't be made: {str(d.get('error', ''))[:140]}", "Ask Jarvis to make it again.")
    except Exception:
        pass

    problems = sum(1 for i in items if i["level"] == "problem")
    warns = sum(1 for i in items if i["level"] == "warn")
    status = "problem" if problems else ("warn" if warns else "ok")
    summary = ("All systems OK." if status == "ok" else
               f"{problems} problem{'s' if problems != 1 else ''}" * bool(problems)
               + (" and " if problems and warns else "") + (f"{warns} thing{'s' if warns != 1 else ''} to know" if warns else "") + ".")
    order = {"problem": 0, "warn": 1}
    return {"checked": now.strftime("%-I:%M:%S %p"), "status": status, "summary": summary,
            "items": sorted(items, key=lambda i: order.get(i["level"], 2))}


def add_found_leads() -> dict:
    """The scan's finds that couldn't be added because the file was open — add them now (add-only, backup first)."""
    from shared import leads_book
    p = DATA / "property_scan" / "last_scan.json"
    sc = _j(p, {})
    rows = sc.get("rows_not_added") or []
    if not rows and sc.get("found_not_added"):
        from shared import property_scan
        rows = property_scan.lead_rows(sc["found_not_added"])
    if not rows:
        return {"ok": False, "message": "Nothing waiting to be added."}
    try:
        res = leads_book.add_leads(rows)
    except leads_book.LeadsError as e:
        return {"ok": False, "message": str(e)}
    sc["added"] = (sc.get("added") or []) + [{"row": a["row"], "address": a.get("property")} for a in res["added"]]
    sc.pop("rows_not_added", None)
    sc.pop("found_not_added", None)
    sc["errors"] = [e for e in sc.get("errors", []) if "open in Excel" not in e]
    p.write_text(json.dumps(sc, indent=1, default=str))
    return {"ok": True, "message": f"Added {len(res['added'])} properties to the Lead Tracker (rows "
                                   f"{', '.join(str(a['row']) for a in res['added'])})."}

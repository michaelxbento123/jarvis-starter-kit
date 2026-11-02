#!/usr/bin/env python3
"""8:00am team briefing — run by Hermes cron (`hermes cron create ... --script
morning_briefing.py --no-agent`); lives in ~/.hermes/scripts (copied there by
Start Jarvis.command / scripts/schedule_jobs.sh).

Between 8:00 and 8:55 each specialist briefs Jarvis at its own time slot (see
SLOTS; each shows as WORKING on the dashboard while it reports). Jarvis then writes ONE prioritized briefing and saves
it; at 9:00 the bridge puts it on __OWNER__'s screen for his meeting with Jarvis
(see bridge/jarvis_bridge/scheduler.py). On Mondays the Real Estate Analyst's
weekly deal digest is folded in.
"""
from __future__ import annotations

def _kit_on(agent, feature=None):
    """Starter Kit: skip this scheduled job when its agent or feature is turned off in setup (kit/settings.json)."""
    import json as _json
    from pathlib import Path as _P
    try:
        s = _json.loads((_P(r"__KIT_ROOT__") / "kit" / "settings.json").read_text(encoding="utf-8"))
    except Exception:
        return True
    a = (s.get("agents") or {}).get(agent)
    if a is None:
        return True
    if not a.get("enabled", True):
        return False
    return feature is None or bool((a.get("features") or {}).get(feature, True))


import concurrent.futures as cf
import importlib.util
import json
import re
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(r"__KIT_ROOT__")   # set by the setup wizard to this kit's folder
BRIDGE = "http://127.0.0.1:8765"
sys.path.insert(0, str(ROOT))

MONDAY = time.localtime().tm_wday == 0
ASKS = {
    "executive_assistant": "Morning briefing for Jarvis: my inboxes over the last day, using email_triage, ONLY my 7 "
                           "priority types in order — events near me (with cost), bills to pay (amount + due date), people I "
                           "know, how many the social page emails came in (the Social Media Manager covers them), job replies, "
                           "your website sales or urgent site issues, real people worth my time, and updates on flights I've "
                           "booked (check-in, delays, changes, cancellations). Skip everything else. Then, with tampa_games, list the "
                           "games under your price limit in the next 7 days (★ your teams first) and how many more are in the next 30.",
    "ads_strategist": "Daily ads briefing for Jarvis: for BOTH Google Ads accounts, run ads_tracking_health (lead with any "
                      "tracking problem), then ads_profit_check — yesterday and the last 7 days vs the 7 before, "
                      "using Google Ads' own numbers (spend, sales, cost per sale, CPC — no revenue or ROAS) — anything that changed sharply, the single most valuable fact-based "
                      "recommendation per account, and a check for policy-flagged ads (fix wording-only problems and list exactly "
                      "what you changed).",
    "swing_trader": "Morning brief for Jarvis as the STOCKBROKER: read your playbook first (market_playbook), then "
                    "futures and the market's trend, overnight news that matters, your open trades (paper_portfolio: money put in, "
                    "profit), and the 1-3 best breakout setups you're watching today with entry/stop/target (or none).",
    "social_media_manager": "Morning update for Jarvis (do NOT make a video now): use social_performance, social_drafts and "
                            "social_inbox — how yesterday's posts did (views, likes, best and worst), anything important in the "
                            "the social page email (TikTok/YouTube/Zernio stats, payouts, account notices), how many drafts are "
                            "waiting for __OWNER__'s review, and one lesson for today's videos. Always include progress toward "
                            "the GOAL (social_goal_status): followers and 30-day views vs 10,000 followers / 100,000 views a "
                            "month, the current pace, and the one change that would speed it up most." + (
                            " MONDAY: also give the weekly growth report from social_growth_report — best and worst "
                            "categories (avg views, TikTok and YouTube separately), top 3 videos, best title style and "
                            "posting time, what competitors are doing, and 3 specific changes for this week." if MONDAY else ""),
    "real_estate_analyst": ("Weekly deal digest for Jarvis: use property_scan_report — the new properties this week's scan "
                            "found and added to the Lead Tracker (address, type, units, county, owner) and which to look at first — "
                            "then the best opportunities and updates in the tracker, with the numbers." if MONDAY else
                            "Quick morning update for Jarvis: use re_rankings — the top 3 leads and why, any lead newly flagged as possibly "
                            "listed for sale or not in flood zone X, and properties found by Jarvis not yet reviewed. Keep it short."),
    "career_agent": "Morning update for Jarvis: review EVERY new LinkedIn job (jobs_new) — read each description (job_detail) "
                    "against my resume and save a fit verdict with reasons (job_fit_save); for the best 1-3 strong fits make a tailored resume copy and a cover letter so they're READY for "
                    "me to submit. Then list: the ready jobs (title, company, remote/on-site, why it fits, link), other good new "
                    "jobs, and any replies from companies I applied to (job_applications). If LinkedIn isn't signed in or my "
                    "resume isn't uploaded, say so first.",
    "documentor": "Morning update for Jarvis, concise bullets: what the team COMPLETED yesterday and what has been STARTED "
                  "today (use history_runs and history_stats for yesterday and today — name the agent and the result, skip "
                  "routine status checks), then __OWNER__'s open items with anything overdue or due today first.",
}
# Each agent has its own slot with Jarvis between 8:00 and 8:55 (the dashboard shows these too).
SLOTS = {
    "executive_assistant": (8, 0),    # Coordinator: email, calendar, personal
    "ads_strategist": (8, 8),
    "swing_trader": (8, 16),
    "social_media_manager": (8, 24),
    "real_estate_analyst": (8, 32),
    "career_agent": (8, 40),          # Career Agent: new LinkedIn jobs, what's ready to submit, replies
    "documentor": (8, 48),            # last: wraps up open items and anything left unfinished
}
WRITE_UP = (8, 55)                    # Jarvis writes the briefing; __OWNER__ sees it at 9:00
HARD_STOP = (8, 58)

TITLES = {"executive_assistant": "Coordinator", "ads_strategist": "Ads Strategist", "market_analyst": "Long-Term Investor", "swing_trader": "Stockbroker",
          "social_media_manager": "Social Media Manager", "real_estate_analyst": "Real Estate Analyst",
          "research_analyst": "Research Analyst", "documentor": "Documenter", "career_agent": "Career Agent"}


def _facts() -> dict[str, str]:
    """Exact facts from Jarvis's own records — no AI involved, so they can't be wrong or invented."""
    import datetime as dt
    out: dict[str, str] = {}
    today = dt.date.today()
    yday = (today - dt.timedelta(days=1)).isoformat()
    tday = today.isoformat()
    names = {"executive_assistant": "Coordinator", "ads_strategist": "Ads Strategist", "market_analyst": "Long-Term Investor", "swing_trader": "Stockbroker",
             "social_media_manager": "Social Media Manager", "real_estate_analyst": "Real Estate Analyst",
             "research_analyst": "Research Analyst", "documentor": "Documenter", "career_agent": "Career Agent"}

    # videos
    try:
        drafts = [json.loads(p.read_text()) for p in sorted((ROOT / "social" / "drafts").glob("*/draft.json"))]
        review = [d for d in drafts if d.get("status") == "pending_review"]
        booked = sorted([d for d in drafts if d.get("status") == "scheduled"], key=lambda d: d.get("post_at") or 0)
        posted = [d for d in drafts if d.get("status") == "posted" and (d.get("posted") or "").startswith(yday)]
        lines = [f"- Waiting for your review: {len(review)}" + "".join(f"\n  - {d.get('title')}" for d in review)]
        def when(ts):
            t = dt.datetime.fromtimestamp(float(ts or 0))
            day = "today" if t.date() == today else "tomorrow" if t.date() == today + dt.timedelta(days=1) else t.strftime("%A")
            return f"{t.strftime('%I:%M %p').lstrip('0')} {day}"
        lines.append(f"- Approved and scheduled to post: {len(booked)}" + "".join(
            f"\n  - {d.get('title')} — posts {when(d.get('post_at'))}" for d in booked))
        lines.append(f"- Posted yesterday: {len(posted)}" + "".join(f"\n  - {d.get('title')}" for d in posted))
        out["Videos (studio records)"] = "\n".join(lines)
    except Exception as e:
        out["Videos (studio records)"] = f"(couldn't read: {e})"

    # emails waiting for a reply
    try:
        from shared import reply_queue
        waiting = reply_queue.pending()
        out["Emails waiting for your reply"] = (f"{len(waiting)} email(s) from people you know that you've read but not answered:"
            + "".join(f"\n- {w['from'].split('<')[0].strip()} — {w['subject']}" for w in waiting[:10])) if waiting \
            else "None — you're caught up."
    except Exception as e:
        out["Emails waiting for your reply"] = f"(couldn't read: {e})"

    # system health (Documenter): quiet failures, late/missed jobs, sign-ins, the leads file left open...
    try:
        from shared import health
        h = health.check()
        out["System health"] = h["summary"] + "".join(f"\n- {i['text']}" + (f" Fix: {i['fix']}" if i.get("fix") else "")
                                                      for i in h["items"][:8])
    except Exception as e:
        out["System health"] = f"(couldn't check: {e})"

    # calendar: today, birthdays this week, suggestions from email waiting for approval
    try:
        from datetime import datetime
        from shared.clients import icloud_calendar as ical
        from shared import calendar_book as cb
        start = datetime.now(ical.TZ).replace(hour=0, minute=0, second=0, microsecond=0)
        evs = ical.events(8, start)
        today = [e for e in evs if e["date"] == start.date().isoformat()]
        bdays = [e for e in evs if re.search(r"birthday|b-?day", e["title"], re.I)]
        sugg = cb.pending()
        out["Calendar"] = ((f"Today: " + "; ".join(f"{e['title']} ({e['when'].split(', ')[-1]})" for e in today)) if today else "Nothing on the calendar today.") \
            + (("\nBirthdays in the next 7 days: " + "; ".join(f"{e['title']} — {e['when'].replace(' (all day)', '')}" for e in bdays)) if bdays else "") \
            + (f"\nEvents found in your email waiting for your OK on the dashboard: {len(sugg)} — " + "; ".join(f"{p['title']} ({cb.when_text(p)})" for p in sugg[:5]) if sugg else "")
    except Exception as e:
        out["Calendar"] = f"(couldn't read the calendar: {e})"

    # what the team did yesterday / has started today
    try:
        runs = [json.loads(l) for l in (ROOT / "logs" / "specialists.jsonl").read_text(errors="ignore").splitlines() if l.strip()]
        def summarize(day):
            rows = [r for r in runs if str(r.get("ts", "")).startswith(day)]
            by = {}
            for r in rows:
                by.setdefault(names.get(r.get("key"), r.get("key")), []).append(r)
            res = []
            for who, rs in by.items():
                acts = sorted({a for r in rs for a in (r.get("actions_taken") or [])})
                res.append(f"- {who}: {len(rs)} job(s)" + (f" (did: {', '.join(acts)})" if acts else ""))
            return res
        extra = []
        for fname, label in (("leads_changes.jsonl", "the Lead Tracker change"), ("social_posts.jsonl", "video posted"),
                             ("ads_changes.jsonl", "ad wording fix")):
            f = ROOT / "logs" / fname
            if f.exists():
                n = sum(1 for l in f.read_text(errors="ignore").splitlines() if f'"ts": "{yday}' in l)
                if n:
                    extra.append(f"- {n} {label}(s)")
        y = summarize(yday) + extra
        t = summarize(tday)
        out["Team activity (records)"] = ("Completed yesterday:\n" + ("\n".join(y) if y else "- nothing recorded")
                                         + "\nStarted today so far:\n" + ("\n".join(t) if t else "- nothing yet"))
    except Exception as e:
        out["Team activity (records)"] = f"(couldn't read: {e})"
    return out


def _specialists():
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
    load_dotenv(__import__("shared.kit", fromlist=["x"]).hermes_home() / ".env")
    pdir = ROOT / "hermes-plugins" / "jarvis"
    spec = importlib.util.spec_from_file_location("jarvis_plugin", pdir / "__init__.py", submodule_search_locations=[str(pdir)])
    mod = importlib.util.module_from_spec(spec)
    sys.modules["jarvis_plugin"] = mod
    spec.loader.exec_module(mod)
    return sys.modules["jarvis_plugin.specialists"]


def _post(path: str, body: dict) -> None:
    req = urllib.request.Request(BRIDGE + path, data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    urllib.request.urlopen(req, timeout=30).read()


def main() -> None:
    if not _kit_on('jarvis', 'morning_briefing'):
        print('This job is turned off in setup (kit/settings.json) — nothing to do.')
        return
    S = _specialists()
    reports: dict[str, str] = {}

    def ask(key: str) -> tuple[str, str]:
        try:
            r = S.run_specialist(key, ASKS[key], deadline_s=600)
            return key, r.get("answer", "")
        except Exception as e:
            return key, f"(couldn't brief: {type(e).__name__}: {str(e)[:150]})"

    # Each agent briefs Jarvis at its own time slot. A slow agent doesn't hold up the next one.
    def at(hm: tuple[int, int]) -> float:
        t = time.localtime()
        return time.mktime((t.tm_year, t.tm_mon, t.tm_mday, hm[0], hm[1], 0, 0, 0, -1))

    started_late = time.time() > at((8, 30))   # e.g. the Mac was asleep at 8:00
    keys = [k for k in ASKS if k in S.SPECIALISTS]      # Starter Kit: only agents turned on in setup brief
    pool = cf.ThreadPoolExecutor(max_workers=max(1, len(keys)))
    futs = {}
    for key in sorted(keys, key=lambda k: SLOTS[k]):
        wait = at(SLOTS[key]) - time.time()
        if wait > 0:
            time.sleep(wait)
        futs[pool.submit(ask, key)] = key
    # Wait for everyone until the write-up time (or longer for stragglers, up to the hard stop).
    # If this started late (the Mac was asleep at 8:00), give the team 20 minutes from now instead.
    late = started_late
    deadline = time.time() + 20 * 60 if late else max(at(WRITE_UP), time.time() + 60)
    try:
        for f in cf.as_completed(futs, timeout=max(1, deadline - time.time())):
            k, text = f.result()
            reports[k] = text
    except cf.TimeoutError:
        try:
            stop_at = time.time() + 5 * 60 if late else at(HARD_STOP)
            for f in cf.as_completed([f for f in futs if not f.done()], timeout=max(1, stop_at - time.time())):
                k, text = f.result()
                reports[k] = text
        except cf.TimeoutError:
            pass   # anyone still talking is left out so 9:00 is on time
    for f, k in futs.items():
        if f.done() and k not in reports:
            reports[k] = f.result()[1]
    pool.shutdown(wait=False, cancel_futures=True)

    got = {k: v for k, v in reports.items() if v and not v.startswith("(couldn't brief")}
    missing = [TITLES[k] for k in keys if k not in got]
    team = "\n\n".join(f"### {TITLES[k]}\n{reports.get(k) or '(no report)'}" for k in keys)
    facts = _facts()
    facts_text = "\n\n".join(f"### {k}\n{v}" for k, v in facts.items())
    team = facts_text + "\n\n" + team
    if not got:
        # Nothing real to report — say so. Never let the write-up invent a briefing.
        briefing = ("Good morning, sir. I don't have a briefing for you this morning — none of the team finished "
                    "reporting in time" + (" (your Mac was asleep at 8:00, so we started late)" if late else "") +
                    ". Ask me for any area and I'll get it now, e.g. \"brief me on my inbox\" or \"how are the ads doing\".")
        briefing += "\n\nFrom my records:\n\n" + facts_text.replace("### ", "")
    else:
        from openai import OpenAI
        resp = OpenAI(timeout=120).chat.completions.create(
            model="gpt-4o-mini", temperature=0,
            messages=[{"role": "system", "content": (
                "You are Jarvis, __OWNER__'s chief of staff (a composed British butler; address him as sir). Write his "
                "9:00am briefing USING ONLY THE FACTS IN THE TEAM REPORTS BELOW. Never add anything that isn't in a "
                "report: no invented tasks, meetings, people, emails, deadlines, numbers or advice. If a report says "
                "there's nothing to report, say that in a few words or skip the area. Start with the things that "
                "need him today (only if the reports contain them), then one short section per area with something "
                "real. Always include, word for word in substance, the record sections (Videos, Emails waiting for "
                "your reply, Team activity) — those come straight from Jarvis's records. Plain text, short lines, "
                "simple dashes, no markdown headings. Under 450 words.")},
                {"role": "user", "content": team}])
        briefing = (resp.choices[0].message.content or "").strip()
        if missing:
            briefing += "\n\nDidn't report in time: " + ", ".join(missing) + "."
    out = ROOT / "journal" / "briefings"
    out.mkdir(parents=True, exist_ok=True)
    day = time.strftime("%Y-%m-%d")
    (out / f"{day}.md").write_text(f"# 9:00am briefing — {day}\n\n{briefing}\n\n---\n## Team reports\n\n{team}\n")
    try:
        _post("/api/briefing/ready", {"date": day})
    except Exception:
        pass   # the bridge also finds the file itself at 9:00
    print(briefing)
    sys.stdout.flush()
    import os
    os._exit(0)   # don't wait on any specialist that ran past the cutoff


def _skipped_today() -> bool:
    """__OWNER__ can skip this job for a day on the Jarvis team calendar ("Skip this day")."""
    import json as _j
    import urllib.request as _u
    try:
        with _u.urlopen("http://127.0.0.1:8765/api/calendar/skipped?rid=" + "job:morning briefing".replace(" ", "%20"), timeout=10) as r:
            return bool(_j.loads(r.read().decode()).get("skipped"))
    except Exception:
        return False


if __name__ == "__main__":
    if _skipped_today():
        print("Skipped today (__OWNER__ skipped it on the team calendar).")
    else:
        main()

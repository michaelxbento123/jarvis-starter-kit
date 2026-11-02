"""Agents dashboard data — one card per specialist: what it's doing right now,
its workload (things waiting on it or on __OWNER__ because of it), its schedule
and recent activity, all in plain English for the main screen.

Reads the files the specialists already write (logs/specialists.jsonl,
logs/specialists_running.json, drafts, paper book, open items) — read-only.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

from fastapi import APIRouter, Request

router = APIRouter(prefix="/api")
ROOT = Path(__file__).resolve().parents[2]
LOGS, DATA = ROOT / "logs", ROOT / "data"

AGENTS = [
    ("executive_assistant", "Coordinator", "Your email, calendar and personal matters — reports to Jarvis",
     ["Briefs Jarvis at 8:00am", "Urgent email alerts every 10 min (quiet 10pm–7am)", "Inbox tidy every hour"]),
    ("ads_strategist", "Ads Strategist", "Google Ads for your business accounts",
     ["Briefs Jarvis at 8:08am", "Monthly owner reports sent to you (1st, 10am)", "Recommend-only (fixes policy-flagged wording)"]),
    ("social_media_manager", "Social Media Manager", "Your page on TikTok and YouTube Shorts",
     ["Briefs Jarvis at 8:24am", "New videos made at 6:00am only for open posting times (up to 6)", "Approved videos post at 9am, 11:30am, 2pm, 4:30pm, 7pm, 9:30pm",
      "Ranks the best categories daily at 5:30am (top videos online + our exact views); growth report Mondays 7:45am",
      "GOAL: the follower and view goals you set"]),
    ("real_estate_analyst", "Real Estate Analyst", "Off-market income properties and the Lead Tracker",
     ["Briefs Jarvis at 8:32am (Mondays: weekly deal digest)", "Property hunt every morning at 6:30 (tax roll + FEMA flood check)", "Up to 3 owner lookups a day"]),
    ("swing_trader", "Stockbroker", "Strong growing stocks breaking out, held days to weeks · $100 + $100/month (practice)",
     ["Briefs Jarvis at 8:16am", "Trades all day: a session every 30 min 9:40am–3:45pm + price watch every minute", "Pre-market 7:00am, study 4:30pm, books 6:30pm, night scan 9:00pm", "Weekends: reviews, backtests, game plan", "Practice money only until you switch real money on"]),
    ("documentor", "Documenter", "Your documents (convert, create, sign) plus the team's history, open items and weekly summary",
     ["Briefs Jarvis at 8:48am", "Nightly journal 11:55pm", "Weekly summary Sundays 6:00pm",
      "Video storage cleanup every 4 weeks (this Mac only)"]),
    ("career_agent", "Career Agent", "LinkedIn jobs · tailored resumes + cover letters · tracks every application",
     ["Searches LinkedIn every morning at 7:15 (the roles and places you chose)", "Briefs Jarvis at 8:40am",
      "You submit every application yourself"]),
    ("fantasy_football", "Fantasy Football", "Your Yahoo league (advice only)",
     ["Waiver pickups Tuesdays 7:00pm", "Lineup check Thursdays 4:00pm", "Final injury check Sundays 11:00am"]),
]


ABOUT = {
    "executive_assistant": [
        "Watches your inboxes and flags only what matters: bills, events, people you know, job replies, flights.",
        "Drafts replies for you — nothing is sent until you approve it.",
        "Runs your Apple Calendar: adds events when you ask, suggests events it finds in emails (you approve each), reminds you of birthdays.",
        "Tidies the inbox every hour; alerts you to urgent email every 10 minutes (quiet 10pm–7am).",
        "Optional: finds sports games in your city under your price limit (fees included) on Friday nights and weekends, checked every morning at 6:45; your teams flagged.",
        "Briefs Jarvis every morning at 8:00."],
    "ads_strategist": [
        "Watches your Google Ads accounts: spend, sales, cost per sale, clicks.",
        "Finds wasted spend and tells you exactly what to change, with click-by-click steps — you make the changes.",
        "Reviews Google's own recommendations honestly (never budget raises).",
        "Only fixes one thing itself: ad wording Google flagged for policy.",
        "Writes monthly owner reports for YOU to review (never sent to owners). Briefs Jarvis at 8:08."],
    "social_media_manager": [
        "Makes original videos for your TikTok and YouTube Shorts page — 6 drafts every morning from 6am, or on request.",
        "Picks a new topic for every video from your topic bank, favoring categories that get the most views.",
        "Nothing posts without your approval; approved videos go out at 9am, 12pm, 3pm, 6pm and 9pm.",
        "Your follower and view goals — tracked daily on its card.",
        "Growth report every Monday: what's working, what isn't, and what competitors are doing.",
        "Briefs Jarvis at 8:24."],
    "real_estate_analyst": [
        "Hunts off-market income properties every morning at 6:30 (county tax rolls + FEMA flood check) and adds them to the Lead Tracker.",
        "Ranks your leads, checks flood zones and whether a property is listed for sale.",
        "Runs the deal math (NOI, cap rate, DSCR, cash-on-cash).",
        "Never changes or removes anything in the Lead Tracker without your OK; doesn't contact owners.",
        "Briefs Jarvis at 8:32 (Mondays: weekly deal digest)."],
    "swing_trader": [
        "Growth/swing trading: strong, growing stocks breaking out of solid bases, held days to weeks (O'Neil, Minervini).",
        "Trades its own PRACTICE account: $100 to start + $100 on the 1st of every month, compounding — inside your money rules.",
        "Every trade lists its reasons and sources; every closed trade gets a written lesson.",
        "Weekends: trade review, rule check-up, backtests, book study, market check, week-ahead calendar, Monday game plan."],
    "market_analyst": [
        "Long-term investing: buys excellent companies to hold for months to years (Graham, Fisher, Lynch).",
        "Its own PRACTICE account: $100 to start + $100 on the 1st of every month, compounding.",
        "Trades a PRACTICE account only, inside your money rules (hard limits checked in code).",
        "Every trade lists its reasons and sources; every closed trade gets a written lesson.",
        "Studies your training library and the markets every weekday at 4:30pm.",
        "Real money only after it passes the graduation test AND you switch it on. Briefs Jarvis at 8:16."],
    "documentor": [
        "Your documents: converts (Word ↔ PDF and more), cleans up formatting, creates letters, contracts and invoices, combines files, fills in forms.",
        "Signs documents with your saved signature — always a preview first; never sends anything; never changes originals.",
        "Keeps the team's record: what every agent did, decisions, open items, nightly journal and Sunday weekly summary.",
        "Runs the System Health check and the 'Needs you' list.",
        "Every 4 weeks removes the oldest 2 weeks of posted videos from this Mac (never from TikTok/YouTube)."],
    "career_agent": [
        "Finds jobs on LinkedIn through Jarvis's own browser (you sign in yourself; it only reads): the roles and places you chose in setup.",
        "For strong fits it makes that job's own copy of your resume (your original is never changed) and writes a cover letter — honest rewording only, nothing invented.",
        "You submit each application yourself, then tap “I applied” — it remembers every company and job title.",
        "Replies from those companies show up as priority email (the Coordinator watches for them) and update the status automatically."],
    "fantasy_football": [
        "Advises your Yahoo team — it never makes moves.",
        "Tuesday 7pm: waiver pickups (only players who could start). Thursday 4pm: lineup check. Sunday 11am: final injury check.",
        "Decides on snap counts, usage, matchups and injuries — not projected points.",
        "Shows your lineup with headshots, stats and projections; writes a short note you can share.",
        "Put it to sleep after the season; it asks to come back in mid-August."],
}


def _active_agents() -> list:
    """AGENTS minus any __OWNER__ put to sleep (e.g. Fantasy Football after the season)."""
    try:
        from shared import agent_state
        off = set(agent_state.sleeping())
    except Exception:
        off = set()
    from shared import kit                  # Starter Kit: agents turned off in setup are hidden everywhere
    return [a for a in AGENTS if a[0] not in off and kit.on(a[0])]


def _jsonl(p: Path, limit: int = 4000) -> list[dict]:
    if not p.exists():
        return []
    out = []
    for line in p.read_text(errors="ignore").splitlines()[-limit:]:
        try:
            out.append(json.loads(line))
        except Exception:
            pass
    return out


def _json(p: Path, default):
    try:
        return json.loads(p.read_text())
    except Exception:
        return default


def _when(ts) -> str:
    """'1:00 PM today' / 'tomorrow' / weekday — always worked out now, never stale."""
    import datetime as _d
    try:
        t = _d.datetime.fromtimestamp(float(ts))
    except Exception:
        return "soon"
    today = _d.date.today()
    day = "today" if t.date() == today else "tomorrow" if t.date() == today + _d.timedelta(days=1) else t.strftime("%A")
    return f"{t.strftime('%I:%M %p').lstrip('0')} {day}"


def _ago(ts: str) -> str:
    try:
        secs = time.time() - time.mktime(time.strptime(ts[:19], "%Y-%m-%d %H:%M:%S"))
    except Exception:
        return ts
    if secs < 90:
        return "just now"
    if secs < 3600:
        return f"{int(secs // 60)} min ago"
    if secs < 86400:
        return f"{int(secs // 3600)} hr ago"
    d = int(secs // 86400)
    return "yesterday" if d == 1 else f"{d} days ago"


def _short(text: str, n: int = 140) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= n else text[: n - 1].rsplit(" ", 1)[0] + "…"


def _sender_parts(sender: str) -> tuple[str, str]:
    import re as _re
    m = _re.match(r'\s*"?([^"<]*?)"?\s*<([^>]+)>', sender or "")
    if m:
        return (m.group(1).strip() or m.group(2).strip()), m.group(2).strip()
    s = (sender or "").strip()
    return s, (s if "@" in s else "")


def _workload(key: str) -> tuple[list[dict], list[dict]]:
    """(stats, tasks) — stats are 2-3 headline numbers, tasks are plain-English to-dos."""
    stats, tasks = [], []
    today = time.strftime("%Y-%m-%d")
    week_ago = time.strftime("%Y-%m-%d", time.localtime(time.time() - 7 * 86400))
    try:
        if key == "social_media_manager":
            drafts = [_json(p, {}) for p in sorted((ROOT / "social" / "drafts").glob("*/draft.json"), reverse=True)]
            pending = [d for d in drafts if d.get("status") == "pending_review"]
            booked = sorted([d for d in drafts if d.get("status") == "scheduled"], key=lambda d: d.get("post_at") or 0)
            # This MONTH (__OWNER__, Oct 22). Views = current views of the videos posted this month; videos he deleted
            # from YouTube are left out, and "live" counts come from TikTok's / YouTube's own profile numbers.
            month = time.strftime("%Y-%m")
            posted = [d for d in drafts if d.get("status") == "posted" and (d.get("posted") or "").startswith(month)]
            vb = {"tiktok": 0, "youtube": 0}
            for d in posted:
                for p in vb:
                    pv = (((d.get("stats") or {}).get("platforms") or {}).get(p) or {})
                    if not pv.get("removed"):
                        vb[p] += int(pv.get("views") or 0)
            have = any((d.get("stats") or {}).get("checked") for d in posted)
            # Oct 22: live counts and this month's views from TikTok's / YouTube's own APIs (platform_videos.json);
            # Zernio's profile numbers lagged (29 videos, 0 followers when there were 35 and 1).
            pvj = _json(DATA / "platform_videos.json", {})
            def _in_month(c):
                try:
                    if str(c).isdigit():
                        return time.strftime("%Y-%m", time.localtime(int(c))) == month
                    from datetime import datetime as _dt          # Oct 24: YouTube times are UTC ("…Z") → __OWNER__'s local month
                    return _dt.fromisoformat(str(c).replace("Z", "+00:00")).astimezone().strftime("%Y-%m") == month
                except Exception:
                    return False
            pv_v = {p: (pvj.get(p) or {}).get("videos") for p in ("tiktok", "youtube")}
            live_tt = len(pv_v["tiktok"]) if pv_v["tiktok"] is not None else None
            live_yt = len(pv_v["youtube"]) if pv_v["youtube"] is not None else None
            for p in ("tiktok", "youtube"):
                if pv_v[p] is not None:
                    vb[p] = sum(int(v.get("views") or 0) for v in pv_v[p] if _in_month(v.get("created")))
                    have = True
            # Oct 24: with YouTube Analytics connected, this month's YouTube views can't be lower than YouTube's own
            # month total (which also counts views on videos deleted later); all-time matches YouTube Studio.
            yt_all = None
            ya_ = (pvj.get("youtube") or {}).get("analytics") or {}
            if ya_:
                if ya_.get("month_name") == month:
                    vb["youtube"] = max(vb["youtube"], int(ya_.get("month") or 0))
                live_all = sum(int(v.get("views") or 0) for v in (pv_v["youtube"] or []))
                yt_all = max(int(ya_.get("all_time") or 0), live_all + int(ya_.get("deleted_videos_views") or 0))
            fol = _json(DATA / "social_followers.json", {})
            mname = time.strftime("%B")
            stats = [{"label": "Waiting for you", "value": str(len(pending))},
                     {"label": "Approved, not posted yet", "value": str(len(booked))},
                     {"label": f"Posted in {mname}", "value": str(len(posted))},
                     {"label": "Live on TikTok now", "value": str(live_tt) if live_tt is not None else "—"},
                     {"label": "Live on YouTube now", "value": str(live_yt) if live_yt is not None else "—"},
                     {"label": f"TikTok views in {mname}", "value": f"{vb['tiktok']:,}" if have else "—"},
                     {"label": f"YouTube views in {mname}", "value": f"{vb['youtube']:,}" if have else "—"},
                     *([{"label": "YouTube views (all time)", "value": f"{yt_all:,}"}] if yt_all is not None else []),
                     {"label": "TikTok followers", "value": str(fol["tiktok"]) if fol.get("tiktok") is not None else "—", "card": False},
                     {"label": "YouTube subscribers", "value": str(fol["youtube"]) if fol.get("youtube") is not None else "—", "card": False}]
            tasks = [{"text": f"Review video: “{d.get('title')}” ({round(d.get('seconds') or 0)}s)", "kind": "needs you",
                      "draft_id": d.get("id")} for d in pending[:5]]
            # Oct 22: the same video live twice on a platform (e.g. the Oct 19 network-glitch repost) — tell __OWNER__;
            # it's only deleted if he asks.
            for p_, nm_ in (("tiktok", "TikTok"), ("youtube", "YouTube")):
                seen_ = {}
                for v_ in pv_v.get(p_) or []:
                    k_ = " ".join((v_.get("desc") or v_.get("title") or "").lower().split())[:45]
                    if k_:
                        seen_.setdefault(k_, []).append(v_)
                for k_, vs_ in seen_.items():
                    if len(vs_) > 1:
                        vw_ = ", ".join(str(int(x.get("views") or 0)) + " views" for x in vs_)
                        nm2_ = _short(vs_[0].get("desc") or vs_[0].get("title") or "", 50)
                        tasks.append({"text": f"Duplicate on {nm_}: “{nm2_}” is live {len(vs_)} times ({vw_}) — tell Jarvis if you want the extra copy deleted",
                                      "kind": "watch"})
            tasks += [{"text": f"Posts {_when(d.get('post_at'))}: “{d.get('title')}”", "kind": "scheduled",
                       "draft_id": d.get("id")} for d in booked[:6]]
            two_days = time.strftime("%Y-%m-%d %H:%M", time.localtime(time.time() - 36 * 3600))
            names = {"tiktok": "TikTok", "youtube": "YouTube"}
            for d in [d for d in drafts if d.get("status") == "posted" and (d.get("posted") or "") >= two_days][:4]:
                live = d.get("live") or {}
                ok = [names.get(k, k) for k, v in live.items() if v.get("url") or v.get("status") in ("published", "posted", "live", "completed", "success")]
                bad = [names.get(k, k) for k in live if names.get(k, k) not in ok]
                hhmm = time.strftime("%-I:%M %p", time.strptime(d["posted"], "%Y-%m-%d %H:%M"))
                day = "today" if d["posted"].startswith(today) else "yesterday"
                if not live:
                    state, kind = "sent — confirming it's live…", "in progress"
                elif bad and d.get("live_final"):
                    state, kind = f"live on {', '.join(ok) or 'nothing'}; problem on {', '.join(bad)}", "problem"
                elif bad:
                    state, kind = f"live on {', '.join(ok) or '—'}; {', '.join(bad)} still processing", "in progress"
                else:
                    state, kind = "live on " + " and ".join(ok) + " ✓", "done"
                pv = (d.get("stats") or {}).get("platforms") or {}
                if pv:
                    state += f" · TikTok {int((pv.get('tiktok') or {}).get('views') or 0):,} views, YouTube {int((pv.get('youtube') or {}).get('views') or 0):,}"
                tasks.append({"text": f"Posted {hhmm} {day}: “{d.get('title')}” — {state}", "kind": kind})
            try:
                from shared import social_goal as _sg
                tasks.insert(0, {"text": _sg.summary_line(), "kind": "goal"})
            except Exception:
                pass
            try:
                from shared import content_growth as _cg
                tasks.append({"text": _cg.summary_line(), "kind": "growth"})
            except Exception:
                pass
            failed = [d for d in drafts if d.get("status") == "approved" and d.get("post_error")]
            tasks += [{"text": f"Couldn't post “{d.get('title')}”: {_short(d['post_error'], 80)}", "kind": "problem"} for d in failed[:3]]
        elif key == "real_estate_analyst":
            used = sum(1 for r in _jsonl(LOGS / "skiptrace.jsonl") if str(r.get("ts", "")).startswith(today))
            from shared import leads_book
            pend = leads_book.pending()
            added = [r for r in _jsonl(LOGS / "leads_changes.jsonl") if str(r.get("ts", "")) >= week_ago and "added" in r]
            scan = _json(DATA / "property_scan" / "last_scan.json", {})
            if _SCAN.get("running"):
                from shared import property_scan as _ps
                tasks.append({"text": "Property scan running now — " + (_ps.PROGRESS.get("step") or "starting")
                                      + (f" ({_ps.PROGRESS['detail']})" if _ps.PROGRESS.get("detail") else ""), "kind": "in progress"})
            elif scan:
                n = len(scan.get("added", []))
                tasks.append({"text": f"Last property scan ({scan.get('finished', '')[5:]}): {n} new propert{'y' if n == 1 else 'ies'} added to the Lead Tracker"
                                      + (f" — {'; '.join(scan['errors'][:2])}" if scan.get("errors") else ""),
                              "kind": "done" if not scan.get("errors") else "watch"})
                for x in scan.get("added", [])[:4]:
                    tasks.append({"text": f"Found: {x.get('address')}, {x.get('city')} — {x.get('property_type')}"
                                          + (f", {x['units']} units" if x.get("units") else "") + f" (row {x.get('row')})", "kind": "report"})
            ins = _json(DATA / "re_insights.json", {})
            if ins:
                tasks.append({"text": f"Top leads right now ({ins.get('total_leads', 0)} in the Lead Tracker · flood-checked "
                                      f"{ins.get('flood_checked', 0)} · listing-checked {ins.get('mls_checked', 0)}):", "kind": "ranked"})
                for r in ins.get("top10", [])[:10]:
                    tasks.append({"text": f"{r['score']}/100 — {r['property']}, {str(r.get('city_county', '')).split(',')[0].title()}"
                                          f" · {r.get('type') or ''}{(' ' + str(r['units']) + ' units') if r.get('units') else ''} (row {r['row']})",
                                  "kind": "ranked",
                                  "detail": "; ".join(r["why"]) + (f" · Deal: {r['deal']}" if r.get("deal") else
                                                                    f" · Needs: {', '.join(r['missing'])}" if r.get("missing") else "")})
                for r in (ins.get("possibly_listed") or [])[:5]:
                    tasks.append({"text": f"Possibly listed for sale: {r['property']} (row {r['row']}) — {r.get('mls_link', '')}", "kind": "watch"})
                if ins.get("excluded"):
                    tasks.append({"text": f"{len(ins['excluded'])} lead(s) break a rule (e.g. not flood zone X) — ask the analyst for the list", "kind": "watch"})
                tasks.append({"text": "Follow-up reminders: " + (f"{len(ins.get('followups', []))} due" if ins.get("followups_enabled")
                                                                 else "off until you start outreach"), "kind": "info"})
            stats = [{"label": "Owner lookups today", "value": f"{used} of 3"},
                     {"label": "Leads added this week", "value": str(len(added))},
                     {"label": "Flood zone X verified", "value": str(sum(1 for r in ins.get("ranked", []) if "flood zone X (FEMA)" in r.get("why", []))) if ins else "—"},
                     {"label": "Possibly listed", "value": str(len(ins.get("possibly_listed") or [])) if ins else "—"},
                     {"label": "Waiting for your OK", "value": str(len(pend))}]
            ptasks = []
            if len(pend) > 1:
                ptasks.append({"text": f"{len(pend)} changes to the Lead Tracker are waiting for your OK (each is listed below)",
                               "kind": "needs you", "leads_all": True})
            for p in pend[:20]:
                what = (f"Change row {p['row']} {p['field'].replace('_', ' ')}: “{p['old']}” → “{p['new'] if p['new'] is not None else '(blank)'}”" if p["kind"] == "change"
                        else f"Remove row {p['row']}: {p['property']}" if p["kind"] == "remove"
                        else "Repair the formulas in the empty rows of the Lead Tracker")
                ptasks.append({"text": f"{what} — {_short(p.get('reason', ''), 120)}", "kind": "needs you", "leads_id": p["id"]})
            tasks[:0] = ptasks
            for r in added[-3:]:
                tasks.append({"text": f"Added row {r.get('row')}: {r.get('added', {}).get('property', '')}", "kind": "done"})
        elif key in ("market_analyst", "swing_trader"):
            from shared import trading_accounts as _TA
            _acct = _TA.AGENT_ACCOUNT[key]
            book = _json(_TA.path("paper", _acct), None)
            if book:
                closed = book.get("closed", [])
                pnl = sum(c.get("pnl", 0) or 0 for c in closed)
                wins = sum(1 for c in closed if (c.get("pnl") or 0) > 0)
                try:
                    import json as _jj
                    _last = _jj.loads(_TA.path("equity", _acct).read_text().strip().splitlines()[-1])
                    _now = _last["equity"] - _TA.deposited(book)
                except Exception:
                    _last, _now = {}, pnl
                # Oct 22 (__OWNER__): plain labels — the practice money it was given, how much of it is in stocks right
                # now, and how much is sitting in cash.
                _vals = {x.get("id") or x.get("ticker"): x.get("value") for x in (_last or {}).get("positions", [])}
                _inv = sum((_vals.get(p.get("id")) or _vals.get(p.get("ticker")) or (p.get("entry", 0) * p.get("qty", 0)))
                           for p in book.get("open", []))
                # Oct 24 (__OWNER__ read $98.44 cash as a loss): show what the whole account is WORTH now = cash + investments
                _worth = book.get("cash", 0) + _inv
                stats = [{"label": "Profit so far", "value": f"{'+' if _now >= 0 else '−'}${abs(_now):,.2f}"},
                         {"label": f"Worth now (started with ${_TA.deposited(book):,.0f} fake)", "value": f"${_worth:,.2f}"},
                         {"label": "Invested now", "value": f"${_inv:,.2f}"},
                         {"label": "Cash (not invested)", "value": f"${book.get('cash', 0):,.2f}"},
                         {"label": "Practice money given (fake)", "value": f"${_TA.deposited(book):,.0f}", "card": False},
                         {"label": "Open trades", "value": str(len(book.get("open", []))), "card": False},
                         {"label": "Standing orders", "value": str(len(book.get("orders") or [])), "card": False},
                         {"label": "Win rate", "value": f"{round(100 * wins / len(closed))}%" if closed else "—", "card": False}]
                tasks = [{"text": f"Holding {p.get('ticker')} — {'bought' if p.get('side') == 'long' else 'shorted'} at ${p.get('entry')}, "
                                  f"stop ${p.get('stop')}, target ${p.get('target')}", "kind": "open trade"}
                         for p in book.get("open", [])[:5]]
                tasks += [{"text": (f"Waiting to {'buy' if o.get('side') == 'long' else 'bet against'} {o['ticker']} if it "
                                    f"{'rises above' if o.get('side') == 'long' else 'drops below'} ${float(o['trigger']):,.2f} (until {o['expires'][5:]})"),
                           "kind": "watch"} for o in (book.get("orders") or [])[:5]]
                tasks += [{"text": f"Closed {c['ticker']}: {'+' if (c.get('pnl') or 0) >= 0 else '−'}${abs(c.get('pnl') or 0):.2f} ({c.get('reason', '')[:40]})",
                           "kind": "done"} for c in closed[-3:][::-1]]
            else:
                stats = [{"label": "Paper account", "value": "$10,000"}, {"label": "Trades", "value": "0"}]
        elif key == "ads_strategist":
            prof = _json(DATA / "ads_profit.json", {})
            track = _json(DATA / "ads_tracking.json", {})
            for acct, name in __import__("shared.kit", fromlist=["x"]).ADS_NAMES.items():
                p = prof.get(acct)
                if p:
                    cps = f"${p['cost_per_sale']:,.0f}" if p.get("cost_per_sale") else "—"
                    stats.append({"label": f"{name} · cost per sale ({p['days']}d)", "value": cps})
                    tasks.append({"text": f"{name} ({p['days']}d): ${p.get('ad_spend', 0):,.0f} spent → {p.get('sales', 0):g} sales, "
                                          f"${p.get('cost_per_sale') or 0:,.0f}/sale (checked {p.get('checked', '')[5:]})", "kind": "stat"})
                else:
                    stats.append({"label": f"{name} · cost per sale", "value": "—"})
                for prob in (track.get(acct) or {}).get("problems", [])[:2]:
                    tasks.append({"text": f"{name} tracking: {_short(prob, 110)}", "kind": "problem"})
            dd = sorted((ROOT / "journal" / "ads").glob("deep-dive-*.md"), reverse=True) if (ROOT / "journal" / "ads").exists() else []
            if dd:
                tasks.append({"text": f"Weekly deep dive ready ({dd[0].stem[10:]})", "kind": "report", "doc": "deep_dive"})
            reps = sorted((_json(p, {}) for p in (DATA / "owner_reports").glob("*.json")), key=lambda r: r.get("created", ""), reverse=True) \
                if (DATA / "owner_reports").exists() else []
            for r in reps:
                if r.get("status") == "ready":
                    tasks.append({"text": f"Review owner report: {r.get('business')} — {r.get('month')}", "kind": "needs you", "report_id": r["id"]})
                elif r.get("status") == "revising":
                    tasks.append({"text": f"Rewriting {r.get('business')} report with your notes…", "kind": "in progress", "report_id": r["id"]})
            changes = [r for r in _jsonl(LOGS / "ads_changes.jsonl") if str(r.get("ts", "")) >= week_ago]
            tasks += [{"text": f"Fixed ad wording: {_short(r.get('summary') or r.get('reason') or 'policy fix', 90)}", "kind": "done"}
                      for r in changes[-3:]]
            recs = _json(DATA / "ads_recommendations.json", {})
            for acct, name in __import__("shared.kit", fromlist=["x"]).ADS_NAMES.items():
                a = (recs.get("accounts") or {}).get(acct) or {}
                if a.get("error"):
                    tasks.append({"text": f"{name}: couldn't read Google's recommendations — {_short(a['error'], 90)}", "kind": "problem"})
                    continue
                if not a:
                    continue
                score = f" · optimization score {a['optimization_score']:g}%" if a.get("optimization_score") is not None else ""
                tasks.append({"text": f"{name}: {a.get('count', 0)} Google recommendation{'s' if a.get('count') != 1 else ''}{score}"
                                      f" (checked {recs.get('updated', '')[5:]})", "kind": "google"})
                for r in (a.get("recommendations") or [])[:8]:
                    tasks.append({"text": f"{name} — {r['what']}" + (f" ({_short(r['campaign'], 40)})" if r.get("campaign") else ""),
                                  "kind": "google",
                                  "detail": " · ".join(x for x in (r.get("amount"), r.get("impact_text")) if x)})
        elif key == "executive_assistant":
            from shared import state_store
            for acc in state_store.list_gmail_accounts():
                if acc.status != "active":
                    tasks.append({"text": f"Reconnect Gmail: {acc.email_address} — in Terminal run: cd <your Jarvis folder> && "
                                          f".venv/bin/python3 scripts/connect_gmail_account.py {acc.account_id}",
                                  "kind": "problem"})
            msgs = state_store.list_inbox_messages()
            _hidden = set(_json(DATA / "email_hidden.json", []))       # Oct 24: emails __OWNER__ archived / hid from the card
            important = [m for m in msgs if getattr(m, "important", False) and m.id not in _hidden]
            from shared import reply_queue as rq
            waiting = rq.pending()
            from shared import calendar_book as cb
            cal = _json(DATA / "calendar_cache.json", {})
            sugg = cb.pending()
            stats = [{"label": "Unread priority", "value": str(len(important))},
                     {"label": "Waiting for your reply", "value": str(len(waiting))},
                     {"label": "On your calendar today", "value": str(len(cal.get("today", []))) if cal else "—", "card": False},
                     {"label": "Calendar suggestions", "value": str(len(sugg)), "card": False}]   # Oct 22: only inside the card
            _tix = _json(DATA / "tampa_tickets.json", {})
            _ng = len(_tix.get("games", [])) + len(_tix.get("favorites_over", [])) + len(_tix.get("no_price_games", []))
            stats.append({"label": "Games on your days (30d)", "value": str(_ng) if _tix.get("configured") and not _tix.get("error") else "—"})
            if cal.get("error"):
                tasks.append({"text": f"Calendar problem: {_short(cal['error'], 120)}", "kind": "problem"})
            tasks += [{"text": f"Confirm: {p['title']}? A backup is saved first.", "kind": "needs you",
                       "cal_id": p["id"], "cal_kind": "delete"} for p in sugg if p.get("type") == "delete_calendar"]
            sugg = [p for p in sugg if p.get("type") != "delete_calendar"]
            tasks += [{"text": f"Add to calendar? {_short(p['title'], 60)} — {cb.when_text(p)}"
                               + (f" @ {_short(p['location'], 40)}" if p.get("location") else ""),
                       "kind": "needs you", "cal_id": p["id"], "detail": f"From: {_short(p.get('from', ''), 60)} — {_short(p.get('why', ''), 120)}"}
                      for p in sugg[:6]]
            tasks += [{"text": "Reply? " + _short(w["from"].split("<")[0].strip(' "'), 28) + ": " + _short(w["subject"], 70),
                       "kind": "reply", "reply_key": w["key"]} for w in waiting[:4]]
            inbox_of = {a.account_id: a.email_address for a in state_store.list_gmail_accounts()}
            try:
                from shared.clients import mailbox as _mb
                inbox_of.update({a.account_id: a.email_address for a in _mb.list_accounts()})
            except Exception:
                pass
            for m in important[:6]:
                name, addr = _sender_parts(m.sender)
                tasks.append({"text": f"{_short(name, 26)} <{addr}>: {_short(m.subject, 70)}" if addr and addr != name else f"{_short(name, 30)}: {_short(m.subject, 70)}",
                              "kind": "email", "email_id": m.id,
                              "detail": f"From {addr or name} · to your {inbox_of.get(m.account_id, m.account_id)} inbox"})
            tasks += [{"text": f"Today: {_short(e['title'], 60)} — {e['when'].split(', ')[-1]}", "kind": "calendar", "card": False}
                      for e in cal.get("today", [])[:4]]
            tasks += [{"text": f"Birthday: {_short(e['title'], 60)} — {e['when'].replace(' (all day)', '')}", "kind": "calendar"}
                      for e in cal.get("birthdays", [])[:3]]
        elif key == "research_analyst":
            rdir = ROOT / "journal" / "research"
            reports = sorted(rdir.glob("*.md"), reverse=True) if rdir.exists() else []
            recent = [p for p in reports if p.name[:10] >= week_ago]
            stats = [{"label": "Reports this week", "value": str(len(recent))}, {"label": "All reports", "value": str(len(reports))}]
            tasks = [{"text": p.stem[11:].replace("-", " ").capitalize(), "kind": "report"} for p in recent[:3]]
        elif key == "fantasy_football":
            from shared import yahoo_fantasy as _yf
            st = _yf.status()
            recs = _jsonl(DATA / "fantasy" / "recommendations.jsonl")
            stats = [{"label": "Yahoo", "value": "connected" if st.get("connected") else "not connected"},
                     {"label": "Advice this week", "value": str(sum(1 for r in recs if r.get("ts", "") >= week_ago))}]
            if st.get("connected") and st.get("last_update"):
                stats.append({"label": "Read from Yahoo", "value": st["last_update"][11:]})
            if not st.get("connected"):
                tasks.append({"text": "Connect your Yahoo league (one time) — click “Connect Yahoo” below", "kind": "needs you"})
            else:
                from shared import yahoo_web as _yw
                c = _yw.cached_roster()
                mu = c.get("matchup") or {}
                if mu.get("opponent"):
                    stats = [{"label": f"Week {c.get('week')} vs {_short(mu['opponent']['team'], 24)}",
                              "value": f"{mu['me']['points']} – {mu['opponent']['points']}"},
                             {"label": "Projected", "value": f"{mu['me']['projected']} – {mu['opponent']['projected']}"}]
                for p in c.get("players", []):
                    if p.get("slot") in ("BN", "IR", "IR+"):
                        continue
                    if p.get("opponent") == "Bye":
                        tasks.append({"text": f"{p['name']} is in your starting lineup but on a BYE this week — swap him out", "kind": "problem"})
                    elif p.get("yahoo_status") in ("O", "IR", "D", "SUSP"):
                        tasks.append({"text": f"{p['name']} is starting but listed {p['yahoo_status']} — check before kickoff", "kind": "problem"})
            names_ = {"waivers": "Waivers", "lineup": "Lineup", "final_check": "Sunday check", "trade": "Trade"}
            for r in reversed(recs[-4:]):
                tasks.append({"text": f"{names_.get(r.get('kind'), 'Advice')} ({r.get('ts', '')[5:]}): {_short(r.get('summary', ''), 150)}", "kind": "advice"})
        elif key == "career_agent":
            from shared import job_hunt as _jh
            s_ = _jh.summary()
            li = _jh.linkedin_status()
            # Oct 24 (__OWNER__): "Heard back" removed — replies from companies show up as priority emails on the Coordinator.
            stats = [{"label": "Applied (30 days)", "value": str(s_["applied_30d"])},
                     {"label": "Ready for you", "value": str(len(s_["ready"]))}]   # LinkedIn status: small dot inside the card (Oct 22)
            if not li["signed_in"]:
                tasks.append({"text": "Sign in to LinkedIn (button below) so it can look for jobs", "kind": "needs you"})
            if not s_["base_resume"]:
                tasks.append({"text": "Upload your resume (Documents button below), then tell Jarvis “that's my resume”", "kind": "needs you"})
            _docs_root = (ROOT / "documents").resolve()
            def _rel_(pth):
                try:
                    return str(Path(pth).resolve().relative_to(_docs_root)) if pth else None
                except Exception:
                    return None
            for j in s_["ready"][:6]:
                files_ = [{"name": Path(x).name, "rel": _rel_docs(x)} for x in (j.get("resume"), j.get("cover_letter")) if x and _rel_docs(x)]
                tasks.append({"text": f"Ready to submit: {_short(j.get('title', ''), 50)} at {_short(j.get('company', ''), 30)}",
                              "kind": "needs you", "job_id": j["id"], "link": j.get("link"), "files": files_,
                              "company": j.get("company"), "work_type": j.get("work_type"),
                              "fit": j.get("fit"), "fit_why": _short(j.get("fit_why", ""), 400), "fitcheck": j.get("fitcheck"),
                              "detail": "Resume + cover letter PDFs are in Downloads → Resume/CoverLetters. Open the job, apply, then tap “I applied”."})
            for a in sorted(s_["heard_back"], key=lambda x: x.get("updates", [{}])[-1].get("date", "") if x.get("updates") else "", reverse=True)[:4]:
                tasks.append({"text": f"{a.get('company')}: {a.get('status')} — {_short(a.get('title', ''), 50)}", "kind": "email"})
            for j in _jh.reviewed(4):
                tasks.append({"text": f"{j['fit'].capitalize()} fit: {_short(j.get('title', ''), 45)} at {_short(j.get('company', ''), 28)}",
                              "kind": "watch", "link": j.get("link"), "detail": _short(j.get("fit_why", ""), 300)})
            if s_["new"]:
                tasks.append({"text": f"{s_['new']} new LinkedIn jobs found — click the card to see them or have the agent rate them now", "kind": "watch"})
            hs2_ = _jh.hunt_status()
            if hs2_.get("finished") and not hs2_.get("running"):
                tasks.append({"text": f"Last LinkedIn search {hs2_['finished'][5:]}: {_short(hs2_.get('result', ''), 120)}",
                              "kind": "problem" if str(hs2_.get("result", "")).startswith("problem") else "done"})
        elif key == "documentor":
            items = [i for i in _json(DATA / "open_items.json", []) if not i.get("done")]
            from shared import doc_tools as _dt, storage as _st
            files = _dt.list_files()
            sig = _dt.signature_status()
            sto = _st.status()
            stats = [{"label": "Open items", "value": str(len(items))},
                     {"label": "Videos on this Mac", "value": f"{sto['videos_gb']} GB"}]
            if not sig.get("ready"):
                tasks.append({"text": ("Signature photo found — ask Jarvis to set up your signature" if sig.get("photos_waiting") else
                                       "Add your signature: send the photo to Claude, or put it in your Jarvis folder → documents → signature"),
                              "kind": "needs you"})
            tasks += [{"text": _short(i.get("text", ""), 100) + (f" (due {i['due']})" if i.get("due") else ""), "kind": "follow-up"}
                      for i in items[:4]]
            tasks += [{"text": f"Document: {f['file']} ({f['modified'][5:]})", "kind": "file"} for f in files[:3]]
            nxt = sto["next_cleanup"]
            tasks.append({"text": f"Next video cleanup {nxt[5:]}: removes posted videos made before {sto['removes_videos_made_before'][5:]} "
                                  "from this Mac only (not TikTok/YouTube)", "kind": "scheduled"})
    except Exception as e:  # a broken source never breaks the screen
        tasks.append({"text": f"Couldn't read this agent's data ({type(e).__name__})", "kind": "problem"})
    return stats, tasks


def _money(x) -> str:
    if x is None:
        return "—"
    return f"-${abs(x):,.2f}" if x < 0 else f"${x:,.2f}"


def _ads_table() -> dict | None:
    """Card: THIS MONTH per account. Detail view: today so far + the last 7 days."""
    from shared import ads_analysis as aa
    data = aa.cached_daily()
    if not data.get("accounts"):
        return None
    from shared.kit import ADS_NAMES as short
    month_rows, today_rows, history = [], [], {}

    def row(name, t):
        return [name, _money(t.get("cost")), f"{round(t.get('sales', 0), 2):g}", _money(t.get("cpc"))] if t \
            else [name, "—", "—", "—"]

    for acct in ("main", "brand"):
        a = data["accounts"].get(acct) or {}
        days = a.get("days") or []
        month_rows.append(row(short[acct], a.get("month")))
        today_rows.append(row(short[acct], days[0] if days else None))
        history[short[acct]] = [[d["date"][5:], _money(d["cost"]), f"{round(d['sales'], 2):g}", _money(d["cpc"])]
                                for d in days]
    import datetime as _dt
    return {"title": f"THIS MONTH ({_dt.date.today().strftime('%B').upper()} 1–{_dt.date.today().day})",
            "columns": ["", "Cost", "Sales", "CPC"], "rows": month_rows, "today": today_rows,
            "history": history, "updated": data.get("updated", "")[11:],
            "note": "Google Ads' own numbers (Sales = conversions). Google can lag up to ~3 hours."}


_RESP_CACHE: dict = {}


def _cached_resp(key: str, ttl: float, fn):
    """Short-lived cache so the phone (and the Mac window) get instant answers; data is at most a few seconds old."""
    hit = _RESP_CACHE.get(key)
    if hit and time.time() - hit[0] < ttl:
        return hit[1]
    val = fn()
    _RESP_CACHE[key] = (time.time(), val)
    return val


@router.get("/agents")
def get_agents():
    return _cached_resp("agents", 6, _get_agents_uncached)


def _get_agents_uncached():
    runs = _jsonl(LOGS / "specialists.jsonl")
    running = _json(LOGS / "specialists_running.json", {})
    today = time.strftime("%Y-%m-%d")
    out = []
    for key, title, role, schedule in _active_agents():
        mine = [r for r in runs if r.get("key") == key]
        live = running.get(key)
        working = bool(live) and time.time() - live.get("started", 0) < 900
        # Background jobs that don't go through an agent conversation still count as working.
        if key == "real_estate_analyst" and _SCAN.get("running"):
            from shared import property_scan as _ps
            step = _ps.PROGRESS.get("step") or "Starting the property scan"
            det = _ps.PROGRESS.get("detail")
            mins = int((time.time() - _SCAN.get("started", time.time())) / 60)
            working, live = True, {"request": f"PROPERTY SCAN RUNNING ({mins} min) — {step}" + (f": {det}" if det else "")}
        if key == "career_agent":
            try:
                from shared import job_hunt as _jhw
                hs_ = _jhw.hunt_status()
                if hs_.get("running") and not working:
                    working, live = True, {"request": hs_.get("step") or "Searching LinkedIn"}
            except Exception:
                pass
        if key == "social_media_manager":
            try:
                from bridge.jarvis_bridge import video_jobs
                if video_jobs.busy() and not working:
                    working, live = True, {"request": video_jobs.status_text().replace("Yes, sir — ", "")}
            except Exception:
                pass
        stats, tasks = _workload(key)
        last = mine[-1] if mine else None
        table = _ads_table() if key == "ads_strategist" else None
        career = None
        if key == "career_agent":
            try:
                from shared import job_hunt as _jh2
                career = {"linkedin": _jh2.linkedin_status().get("signed_in", False), "applied": sorted([{"company": a.get("company"), "title": a.get("title"), "applied": a.get("applied"),
                                              "status": a.get("status"), "link": a.get("link"), "source": a.get("source", "")}
                                             for a in _jh2.applications()], key=lambda a: a.get("applied") or "", reverse=True),
                          "new": [{"id": j.get("id"), "title": j.get("title"), "company": j.get("company"), "location": j.get("location") or j.get("where"),
                                   "link": j.get("link"), "found": j.get("found"), "big": j.get("big_company"), "group": j.get("group"),
                                   "work_type": j.get("work_type")}
                                  for j in _jh2.new_leads(40)],
                          "fits": [{"id": j.get("id"), "fitcheck": j.get("fitcheck"), "title": j.get("title"), "company": j.get("company"), "location": j.get("location"),
                                    "fit": j.get("fit"), "why": j.get("fit_why"), "link": j.get("link"), "work_type": j.get("work_type"),
                                    "preparing": j.get("id") in _PREPARING, "status": j.get("status"),
                                    "files": [{"name": Path(x).name, "rel": _rel_docs(x)} for x in (j.get("resume"), j.get("cover_letter"))
                                              if x and str(x).endswith(".pdf") and _rel_docs(x)] if j.get("status") == "ready" else [],
                                    "has_resume": bool(j.get("resume") or j.get("resume_docx")),
                                    "resume_pages": j.get("resume_pages"),
                                    "saved_to": [v.get("as") for v in (j.get("exported") or {}).values()]}
                                   for j in _jh2.reviewed(20)]}
            except Exception:
                career = None
        games = None
        if key == "executive_assistant":
            try:
                from shared import tampa_tickets as _tt
                games = _tt.card_games()
            except Exception:
                games = None
        out.append({
            "games": games,
            "career": career,
            "table": table,
            "key": key, "title": title, "role": role, "schedule": schedule, "about": ABOUT.get(key, []),
            "status": "working" if working else "idle",
            "now": _short(live.get("request", ""), 160) if working else None,
            "runs_today": sum(1 for r in mine if str(r.get("ts", "")).startswith(today)),
            "last": {"when": _ago(last["ts"]), "task": _short(last.get("request", ""), 120),
                     "result": _short(last.get("answer", ""), 220)} if last else None,
            "stats": stats, "tasks": tasks,
            "history": [{"when": _ago(r["ts"]), "at": r["ts"][:16], "task": _short(r.get("request", ""), 200),
                         "result": r.get("answer", ""), "actions": r.get("actions_taken", []),
                         "seconds": r.get("seconds")} for r in reversed(mine[-8:])],
        })
    return {"agents": out, "updated": time.strftime("%I:%M %p").lstrip("0")}


@router.post("/social/watch/{draft_id}")
def watch_draft(draft_id: str):
    """Open a video draft in the Mac's video player (QuickTime)."""
    import re, subprocess
    if not re.fullmatch(r"[\w-]+", draft_id):
        return {"ok": False, "error": "bad id"}
    video = ROOT / "social" / "drafts" / draft_id / "video.mp4"
    if not video.exists():
        return {"ok": False, "error": "That draft's video file isn't there anymore."}
    __import__("shared.kit", fromlist=["x"]).open_path(str(video))
    return {"ok": True}


# ---- in-app video review -------------------------------------------------------
# The UI plays drafts straight from here, and approve/reject happen directly
# (no AI round-trip), so reviewing is instant.

def _draft(draft_id: str) -> dict | None:
    import re
    if not re.fullmatch(r"[\w-]+", draft_id or ""):
        return None
    p = ROOT / "social" / "drafts" / draft_id / "draft.json"
    return _json(p, None) if p.exists() else None


@router.get("/social/review-queue")
def review_queue():
    rows = []
    for p in sorted((ROOT / "social" / "drafts").glob("*/draft.json"), reverse=True):
        d = _json(p, {})
        if d.get("status") in ("pending_review", "scheduled", "revising") and (p.parent / "video.mp4").exists():
            rows.append({"id": d.get("id"), "title": d.get("title"), "caption": d.get("caption"),
                         "hashtags": d.get("hashtags") or [], "seconds": round(d.get("seconds") or 0),
                         "created": d.get("created"), "status": d.get("status"),
                         "posts_at": _when(d.get("post_at")) if d.get("post_at") else None, "why": d.get("topic_source"),
                         "note": d.get("feedback") if d.get("status") == "revising" else None,
                         "pin_comment": d.get("pin_comment") or None, "hook_text": d.get("hook_text") or None})
    rows.sort(key=lambda r: (r["status"] != "pending_review", r["created"] or ""))
    return {"videos": rows}


@router.get("/social/video/{draft_id}")
def video_file(draft_id: str):
    from fastapi.responses import FileResponse, JSONResponse
    d = _draft(draft_id)
    video = ROOT / "social" / "drafts" / draft_id / "video.mp4"
    if not d or not video.exists():
        return JSONResponse({"error": "not found"}, status_code=404)
    return FileResponse(video, media_type="video/mp4")


@router.post("/social/review/{draft_id}")
async def review_draft(draft_id: str, body: dict):
    """body: {"decision": "approve"|"reject", "feedback": "..."}"""
    import asyncio, os
    from shared import video_studio as vs
    from bridge.jarvis_bridge import ws
    d = _draft(draft_id)
    if not d:
        return {"ok": False, "error": "That draft doesn't exist anymore."}
    decision, feedback = body.get("decision"), (body.get("feedback") or "").strip() or None
    if decision not in ("approve", "reject"):
        return {"ok": False, "error": "decision must be approve or reject"}
    await asyncio.to_thread(vs.set_status, draft_id, "approved" if decision == "approve" else "rejected", feedback)
    if decision == "reject":
        msg = f"Understood, sir. “{d.get('title')}” is rejected" + (" and your notes are saved for every future video." if feedback else ".")
        out = {"ok": True, "message": msg}
    elif not os.environ.get("ZERNIO_API_KEY"):
        msg = f"Approved, sir — but posting isn't connected (no Zernio key), so “{d.get('title')}” is saved, not posted."
        out = {"ok": True, "message": msg}
    else:
        try:
            s = await asyncio.to_thread(vs.schedule_post, draft_id)
            msg = f"Approved, sir. “{d.get('title')}” posts to TikTok and YouTube Shorts at {s['posts_at']}."
            out = {"ok": True, "message": msg, "posts_at": s["posts_at"]}
        except Exception as e:
            msg = f"Approved, sir, but I couldn't book a posting slot: {str(e)[:150]}"
            out = {"ok": False, "message": msg}
    try:
        await ws.broadcast_response_final(msg)
    except Exception:
        pass
    return out


@router.post("/ui/show-videos")
async def show_videos(body: dict | None = None):
    """Called by Jarvis's social_show_videos tool: pops the review player open on screen."""
    import time as _t
    from bridge.jarvis_bridge import ws
    await ws.hub.broadcast({"type": "state_patch", "patch": {
        "video_review": {"open": True, "draft_id": (body or {}).get("draft_id"), "nonce": _t.time()}}})
    return {"ok": True}


@router.get("/library")
async def library_list():
    """The Documenter's library (documents __OWNER__ keeps), e.g. the JARVIS Build Overview."""
    from shared import doc_library
    return {"items": doc_library.items()}


@router.get("/library/{doc_id}/{fmt}")
async def library_file(doc_id: str, fmt: str, download: int = 0):
    from fastapi.responses import FileResponse
    from fastapi import HTTPException
    from shared import doc_library
    if fmt not in doc_library.FORMATS:
        raise HTTPException(404, "unknown format")
    try:
        p = doc_library.path(doc_id, fmt)
    except Exception as e:
        raise HTTPException(404, str(e))
    headers = {"Cache-Control": "no-cache"}
    if download or fmt in ("docx", "md"):
        return FileResponse(p, media_type=doc_library.FORMATS[fmt], filename=p.name, headers=headers)
    return FileResponse(p, media_type=doc_library.FORMATS[fmt], headers=headers)


@router.post("/ui/show-library")
async def show_library(body: dict | None = None):
    """Called by Jarvis's library_show tool: opens the document window on every screen (Mac and phone)."""
    import time as _t
    from bridge.jarvis_bridge import ws
    await ws.hub.broadcast({"type": "state_patch", "patch": {"library_view": {
        "open": True, "doc_id": (body or {}).get("doc_id"), "nonce": _t.time()}}})
    return {"ok": True}


@router.post("/ui/show-leads")
async def show_leads(body: dict | None = None):
    """Called by Jarvis's leads_show tool: pops the Leads window open on every screen (Mac and phone)."""
    import time as _t
    from bridge.jarvis_bridge import ws
    await ws.hub.broadcast({"type": "state_patch", "patch": {"leads_view": {"open": True, "nonce": _t.time()}}})
    return {"ok": True}


@router.post("/social/delete/{draft_id}")
async def delete_draft(draft_id: str):
    import asyncio
    from shared import video_studio as vs
    from bridge.jarvis_bridge import ws
    r = await asyncio.to_thread(vs.delete_drafts, [draft_id])
    if not r["deleted"]:
        return {"ok": False, "message": "That video was already gone."}
    msg = f"Deleted, sir: “{r['deleted'][0]['title']}”." + (" " + " ".join(r["notes"]) if r["notes"] else "")
    try:
        await ws.broadcast_response_final(msg)
    except Exception:
        pass
    return {"ok": True, "message": msg}


_revising: set[str] = set()


def _load_specialists():
    import importlib.util, sys
    if "jarvis_plugin.specialists" in sys.modules:
        return sys.modules["jarvis_plugin.specialists"]
    from dotenv import load_dotenv
    load_dotenv(__import__("shared.kit", fromlist=["x"]).hermes_home() / ".env")   # OPENAI_API_KEY
    pdir = ROOT / "hermes-plugins" / "jarvis"
    spec = importlib.util.spec_from_file_location("jarvis_plugin", pdir / "__init__.py", submodule_search_locations=[str(pdir)])
    mod = importlib.util.module_from_spec(spec)
    sys.modules["jarvis_plugin"] = mod
    spec.loader.exec_module(mod)
    return sys.modules["jarvis_plugin.specialists"]


@router.post("/social/revise/{draft_id}")
async def revise_draft(draft_id: str, body: dict):
    """__OWNER__'s note on a draft -> the Social Media Manager remakes it to match,
    the old draft is deleted, and the fixed one pops up for review."""
    import asyncio
    from shared import video_studio as vs
    from bridge.jarvis_bridge import ws
    d = _draft(draft_id)
    note = (body.get("note") or "").strip()
    if not d:
        return {"ok": False, "message": "That video doesn't exist anymore."}
    if not note:
        return {"ok": False, "message": "Write what you'd like changed first."}
    if draft_id in _revising:
        return {"ok": False, "message": "That one is already being fixed."}
    await asyncio.to_thread(vs.set_status, draft_id, "revising", note)   # also saves the note to the style guide
    _revising.add(draft_id)
    asyncio.create_task(_revise_job(draft_id, d, note))
    msg = f"On it, sir. Fixing “{d.get('title')}” — the new version will pop up here in a few minutes."
    await ws.broadcast_response_final(msg)
    return {"ok": True, "message": msg}


async def _revise_job(draft_id: str, d: dict, note: str) -> None:
    import asyncio
    from shared import video_studio as vs
    from bridge.jarvis_bridge import ws
    request = (
        f"__OWNER__ watched your video draft {draft_id} and wants it fixed. HIS NOTE: \"{note}\"\n\n"
        f"Make a revised version that does exactly what the note asks and keeps everything he didn't mention. "
        f"Call social_make_video with revises=\"{draft_id}\" (that replaces the old draft automatically). "
        f"All the normal rules still apply (over 61 seconds, original, accurate).\n\n"
        f"The current draft:\nTitle: {d.get('title')}\nCaption: {d.get('caption')}\nHashtags: {d.get('hashtags')}\n"
        f"Scenes: {json.dumps(d.get('scenes') or [], ensure_ascii=False)}"
    )
    answer = ""
    try:
        S = await asyncio.to_thread(_load_specialists)
        r = await asyncio.to_thread(S.run_specialist, "social_media_manager", request)
        answer = r.get("answer", "")
    except Exception as e:
        answer = f"{type(e).__name__}: {e}"
    finally:
        _revising.discard(draft_id)
    new = [x for x in (_json(p, {}) for p in (ROOT / "social" / "drafts").glob("*/draft.json")) if x.get("revision_of") == draft_id]
    if new:
        n = sorted(new, key=lambda x: x.get("created") or "")[-1]
        if (ROOT / "social" / "drafts" / draft_id).exists():          # make sure the old one is gone
            await asyncio.to_thread(vs.delete_drafts, [draft_id])
        await ws.hub.broadcast({"type": "state_patch", "patch": {
            "video_review": {"open": True, "draft_id": n["id"], "nonce": time.time()}}})
        await ws.broadcast_response_final(f"Here's the fixed version, sir: “{n.get('title')}”. The old one is deleted.")
    else:
        if (ROOT / "social" / "drafts" / draft_id).exists():          # put it back for review
            await asyncio.to_thread(vs.set_status, draft_id, "pending_review")
        await ws.broadcast_response_final(
            f"Sorry, sir — I couldn't finish the fixed version of “{d.get('title')}”. The original is still there. "
            f"What happened: {_short(answer, 220)}")


# ---- 9:00am briefing with __OWNER__ -----------------------------------------------

BRIEFINGS = ROOT / "journal" / "briefings"
PRESENTED = DATA / "briefing_presented.txt"


def briefing_text(day: str | None = None) -> str | None:
    day = day or time.strftime("%Y-%m-%d")
    p = BRIEFINGS / f"{day}.md"
    if not p.exists():
        return None
    body = p.read_text(errors="ignore")
    body = body.split("\n---\n")[0]                       # just Jarvis's briefing, not the raw team reports
    return "\n".join(l for l in body.splitlines() if not l.startswith("# ")).strip()


@router.get("/briefing/today")
def get_briefing():
    t = briefing_text()
    return {"date": time.strftime("%Y-%m-%d"), "text": t, "ready": bool(t)}


@router.post("/briefing/ready")
def briefing_ready(body: dict | None = None):
    return {"ok": True}   # the 9:00 check in scheduler.py picks it up from the file


async def present_briefing_if_due() -> None:
    """At 9:00 (or the first moment after, if the Mac was asleep) put today's
    briefing on screen once."""
    from bridge.jarvis_bridge import ws
    now = time.localtime()
    if (now.tm_hour, now.tm_min) < (9, 0) or now.tm_hour >= 21:
        return
    today = time.strftime("%Y-%m-%d")
    try:
        if PRESENTED.read_text().strip() == today:
            return
    except OSError:
        pass
    text = briefing_text(today)
    if not text:
        return
    PRESENTED.parent.mkdir(exist_ok=True)
    PRESENTED.write_text(today)
    await ws.broadcast_response_final("Good morning, sir. Your 9 o'clock briefing is ready — the team has reported in.")
    await ws.hub.broadcast({"type": "state_patch", "patch": {
        "briefing": {"open": True, "date": today, "text": text, "nonce": time.time()}}})


@router.post("/ui/show-briefing")
async def show_briefing(body: dict | None = None):
    from bridge.jarvis_bridge import ws
    text = briefing_text()
    if text:
        await ws.hub.broadcast({"type": "state_patch", "patch": {
            "briefing": {"open": True, "date": time.strftime("%Y-%m-%d"), "text": text, "nonce": time.time()}}})
    return {"ok": bool(text)}


@router.post("/notify")
async def notify(body: dict):
    """Scheduled scripts post a message to Jarvis's reply box (text only, no voice)."""
    from bridge.jarvis_bridge import ws
    text = (body or {}).get("text", "").strip()
    if text:
        await ws.broadcast_response_final(text)
    return {"ok": bool(text)}


# ---- owner reports: review on the dashboard, notes -> rewrite, then to Gmail ----

REPORTS = DATA / "owner_reports"


def _report(rid: str) -> dict | None:
    import re
    if not re.fullmatch(r"[\w-]+", rid or ""):
        return None
    p = REPORTS / f"{rid}.json"
    return _json(p, None) if p.exists() else None


def _save_report(r: dict) -> None:
    REPORTS.mkdir(parents=True, exist_ok=True)
    (REPORTS / f"{r['id']}.json").write_text(json.dumps(r, indent=1))


@router.get("/ads/reports")
def list_reports():
    rows = sorted((_json(p, {}) for p in REPORTS.glob("*.json")), key=lambda r: r.get("created", ""), reverse=True) \
        if REPORTS.exists() else []
    return {"reports": [{k: r.get(k) for k in ("id", "business", "account", "month", "subject", "body", "status",
                                                "note", "updated", "created", "gmail")}
                        | {"versions": len(r.get("versions") or [])} for r in rows[:12]]}


@router.post("/ads/reports/show")
async def show_reports(body: dict | None = None):
    from bridge.jarvis_bridge import ws
    await ws.hub.broadcast({"type": "state_patch", "patch": {"report_review": {"open": True, "nonce": time.time()}}})
    return {"ok": True}


@router.post("/ads/reports/{rid}/to-gmail")
async def report_to_gmail(rid: str):
    import asyncio, os
    from shared.clients import gmail
    r = _report(rid)
    if not r:
        return {"ok": False, "message": "That report isn't there anymore."}
    to = os.environ.get("ADS_REPORT_TO", "").strip() or __import__("shared.kit", fromlist=["x"]).personal("ads_strategist", "report_email", "") or __import__("shared.kit", fromlist=["x"]).owner_info("email", "")
    try:
        d = await asyncio.to_thread(gmail.create_draft, os.environ.get("ADS_REPORT_FROM_ACCOUNT", "primary"), to,
                                    f"[Draft owner report] {r['subject']}", r["body"])
    except Exception as e:
        return {"ok": False, "message": f"Couldn't reach Gmail: {str(e)[:160]}"}
    r.update(status="in_gmail", gmail={"draft_id": d.get("draft_id"), "to": to, "when": time.strftime("%Y-%m-%d %H:%M")})
    _save_report(r)
    return {"ok": True, "message": f"It's in your Gmail Drafts, addressed to you ({to}). Forward it to the owner when you're ready."}


@router.post("/ads/reports/{rid}/discard")
async def report_discard(rid: str):
    r = _report(rid)
    if not r:
        return {"ok": False, "message": "Already gone."}
    r["status"] = "discarded"
    _save_report(r)
    return {"ok": True, "message": f"Set aside the {r.get('business')} report."}


_rewriting: set[str] = set()


@router.post("/ads/reports/{rid}/revise")
async def report_revise(rid: str, body: dict):
    import asyncio
    from bridge.jarvis_bridge import ws
    r = _report(rid)
    note = (body.get("note") or "").strip()
    if not r:
        return {"ok": False, "message": "That report isn't there anymore."}
    if not note:
        return {"ok": False, "message": "Write what you'd like changed first."}
    if rid in _rewriting:
        return {"ok": False, "message": "That report is already being rewritten."}
    r.update(status="revising", note=note)
    _save_report(r)
    _rewriting.add(rid)
    asyncio.create_task(_rewrite_job(rid, r, note))
    msg = f"On it, sir. The Ads Strategist is rewriting the {r.get('business')} report with your notes."
    await ws.broadcast_response_final(msg)
    return {"ok": True, "message": msg}


async def _rewrite_job(rid: str, r: dict, note: str) -> None:
    import asyncio
    from bridge.jarvis_bridge import ws
    request = (
        f"__OWNER__ reviewed your monthly owner report for {r.get('business')} ({r.get('month')}) and wants changes. "
        f"HIS NOTES: \"{note}\"\n\nRewrite it to do exactly what the notes say and keep everything else. Pull fresh "
        f"numbers only if the notes ask for something new. Save it with ads_owner_report_draft "
        f"(account='{r.get('account')}', revises='{rid}').\n\nCURRENT SUBJECT: {r.get('subject')}\n\nCURRENT REPORT:\n{r.get('body')}"
    )
    answer = ""
    try:
        S = await asyncio.to_thread(_load_specialists)
        res = await asyncio.to_thread(S.run_specialist, "ads_strategist", request)
        answer = res.get("answer", "")
    except Exception as e:
        answer = f"{type(e).__name__}: {e}"
    finally:
        _rewriting.discard(rid)
    cur = _report(rid) or {}
    if cur.get("status") == "ready" and cur.get("updated", "") >= r.get("updated", ""):
        await ws.broadcast_response_final(f"The rewritten {r.get('business')} report is ready, sir.")
        await ws.hub.broadcast({"type": "state_patch", "patch": {"report_review": {"open": True, "report_id": rid, "nonce": time.time()}}})
    else:
        cur.update(status="ready")
        _save_report(cur)
        await ws.broadcast_response_final(
            f"Sorry, sir — the rewrite of the {r.get('business')} report didn't come through, so the previous version is still there. "
            f"What happened: {_short(answer, 200)}")


@router.get("/ads/deep-dive")
def latest_deep_dive():
    d = ROOT / "journal" / "ads"
    files = sorted(d.glob("deep-dive-*.md"), reverse=True) if d.exists() else []
    if not files:
        return {"ready": False, "text": None}
    return {"ready": True, "date": files[0].stem[10:], "text": files[0].read_text(errors="ignore")}


@router.post("/ads/refresh-profit")
async def refresh_profit():
    """Re-pull both accounts from Google Ads for the dashboard (today + last 7 days, and last 30 days)."""
    import asyncio
    from shared import ads_analysis as aa
    await asyncio.to_thread(aa.refresh_daily, 7)
    out = {}
    for acct in ("main", "brand"):
        try:
            r = await asyncio.to_thread(aa.profit_check, acct, 30)
            out[acct] = {k: r["this_period"].get(k) for k in ("ad_spend", "sales", "cost_per_sale")}
        except Exception as e:
            out[acct] = f"error: {str(e)[:120]}"
    return {"ok": True, "result": out}


# ---- emails waiting for __OWNER__'s reply ---------------------------------------------

@router.get("/inbox/awaiting")
def inbox_awaiting():
    from shared import reply_queue as rq
    cache = _json(DATA / "awaiting_reply.json", {})
    return {"items": rq.pending(), "updated": cache.get("updated", ""), "errors": cache.get("errors", [])}


@router.get("/inbox/message")
async def inbox_message(provider: str, account: str, id: str):
    import asyncio
    from shared import reply_queue as rq
    try:
        return {"ok": True, **(await asyncio.to_thread(rq.message, provider, account, id))}
    except Exception as e:
        return {"ok": False, "error": str(e)[:200]}


@router.post("/inbox/decide")
async def inbox_decide(body: dict):
    from shared import reply_queue as rq
    key, decision = body.get("key"), body.get("decision")
    if not key or decision not in ("skip", "later"):
        return {"ok": False}
    rq.decide(key, decision)
    return {"ok": True, "message": "Got it — no reply needed." if decision == "skip" else "I'll bring it back tomorrow."}


@router.post("/inbox/draft-reply")
async def inbox_draft_reply(body: dict):
    """Write the reply as a draft in the same conversation (never sent)."""
    import asyncio
    from shared import reply_queue as rq
    try:
        r = await asyncio.to_thread(rq.write_reply, body["provider"], body["account"], body["id"],
                                    body.get("thread_id"), body.get("note", ""), body.get("draft_id"))
    except Exception as e:
        return {"ok": False, "message": f"Couldn't write the draft: {str(e)[:180]}"}
    rq.decide(body["key"], "drafted", {"draft": r})
    where = "your Gmail Drafts (in the same conversation)" if body["provider"] == "gmail" else "your iCloud Drafts folder"
    return {"ok": True, **r, "message": f"Saved to {where}. Nothing was sent — send it from your mail app when it's right."}


@router.get("/inbox/attachment")
async def inbox_attachment(provider: str, account: str, id: str, ref: str):
    import asyncio
    from fastapi.responses import JSONResponse, Response
    from shared import reply_queue as rq
    try:
        data, mime = await asyncio.to_thread(rq.attachment, provider, account, id, ref)
    except Exception as e:
        return JSONResponse({"error": str(e)[:150]}, status_code=404)
    return Response(content=data, media_type=mime or "application/octet-stream",
                    headers={"Cache-Control": "private, max-age=3600"})


@router.post("/leads/decide")
async def leads_decide(body: dict):
    """__OWNER__ approves or rejects a change/removal the Real Estate Analyst proposed for the Lead Tracker."""
    import asyncio
    from shared import leads_book
    try:
        r = await asyncio.to_thread(leads_book.decide, body.get("id", ""), bool(body.get("approve")), body.get("reason") or "")
    except leads_book.LeadsError as e:
        return {"ok": False, "message": str(e)}
    return {"ok": True, "message": "Done — the change is in your the Lead Tracker file (a backup was saved first)." if r["applied"]
            else "Rejected — nothing in the file was changed."}


_SCAN: dict = {"running": False}


@router.post("/leads/scan")
async def leads_scan_now():
    """Start the property hunt now (runs in the background; can take a while the first time)."""
    import asyncio
    from bridge.jarvis_bridge import ws
    if _SCAN["running"]:
        return {"ok": False, "message": "A scan is already running."}

    async def job():
        from shared import property_scan
        _SCAN["running"] = True
        _SCAN["started"] = time.time()
        try:
            r = await asyncio.to_thread(property_scan.scan)
            n = len(r.get("added", []))
            msg = f"Property scan finished, sir: {n} new propert{'y' if n == 1 else 'ies'} added to the Lead Tracker."
            if r.get("errors"):
                msg += " Notes: " + "; ".join(r["errors"][:3])
        except Exception as e:
            msg = f"The property scan ran into a problem: {str(e)[:200]}"
        finally:
            _SCAN["running"] = False
        await ws.broadcast_response_final(msg)
    asyncio.create_task(job())
    return {"ok": True, "message": "Scan started — the first one downloads the county tax rolls, so it can take 10-30 minutes."}


@router.post("/social/make-videos")
async def make_videos(body: dict):
    """Queue new videos (used by the 6am script). wait=true holds the call until they're all done."""
    from bridge.jarvis_bridge import video_jobs
    n = max(1, min(int(body.get("count") or 1), 6))
    if body.get("source") == "morning":   # only make what today's open posting slots need (Oct 22)
        import asyncio as _a
        from shared import video_studio as _vs
        need = await _a.to_thread(_vs.morning_count, n)
        if need == 0:
            return {"ok": True, "message": "No new videos needed this morning — ready videos already fill today's posting slots.",
                    "status": "skipped"}
        n = need
    msg = video_jobs.enqueue(body.get("request") or f"Make {n} new videos", n, source=body.get("source", "api"))
    if body.get("wait"):
        await video_jobs.wait_until_idle(float(body.get("timeout") or 3600))
    return {"ok": True, "message": msg, "status": video_jobs.status_text()}


@router.get("/social/video-jobs")
async def video_jobs_status():
    from bridge.jarvis_bridge import video_jobs
    return {"busy": video_jobs.busy(), "status": video_jobs.status_text()}


@router.get("/social/monthly")
def social_monthly_view():
    """Month-by-month TikTok + YouTube views and followers for the Social Media Manager's graph."""
    from shared import social_monthly as sm
    try:
        if not (DATA / "social_monthly.json").exists():
            sm.record()
    except Exception:
        pass
    return sm.months()


@router.post("/jobs/decide")
async def jobs_decide(body: dict):
    """__OWNER__ tapped “I applied” (logged in the tracker) or “Skip” on a job the Career Agent prepared."""
    import asyncio
    from shared import job_hunt as jh
    jid = body.get("id", "")
    if body.get("approve"):
        r = await asyncio.to_thread(jh.mark_applied, jid)
    else:
        r = await asyncio.to_thread(jh.set_status, jid, "skipped", "__OWNER__ tapped Not interested")
        r = {"ok": r.get("ok"), "message": "Removed — it won't come back." if r.get("ok") else r.get("message")}
    _RESP_CACHE.pop("agents", None)
    return r


@router.post("/jobs/linkedin-login")
async def jobs_linkedin_login():
    """Opens Jarvis's browser window on this Mac so __OWNER__ can sign in to LinkedIn once (Jarvis never sees the password)."""
    import asyncio, subprocess, sys
    from shared import job_hunt as jh
    r = await asyncio.to_thread(jh.run_li, "detect", timeout=90)
    if r.get("ok"):
        _RESP_CACHE.pop("agents", None)
        return {"ok": True, "message": "Already signed in to LinkedIn ✓"}
    log = open(ROOT / "logs" / "linkedin_login.log", "a")
    subprocess.Popen([sys.executable, "-m", "shared.linkedin_web", "login"], cwd=str(ROOT), stdout=log, stderr=log,
                     start_new_session=True)
    return {"ok": True, "message": "A browser window is opening on your Mac — sign in to LinkedIn there. It closes by itself when you reach your LinkedIn home page."}


@router.post("/jobs/resume")
async def jobs_resume_upload(request: Request):
    """“Upload new resume” on the Career Agent card: saves it in documents/uploads and makes it the base resume."""
    import asyncio, re as _re
    from fastapi import UploadFile
    from shared import job_hunt as jh
    form = await request.form()
    f = next((v for _k, v in form.multi_items() if isinstance(v, UploadFile) or hasattr(v, "filename")), None)
    if not f:
        return {"ok": False, "message": "No file came through — try again."}
    name = _re.sub(r"[^\w\-. ()&,]", "_", Path(f.filename or "resume").name).strip() or "resume.pdf"
    if Path(name).suffix.lower() not in (".pdf", ".docx", ".doc"):
        return {"ok": False, "message": "Please upload a PDF or Word resume."}
    up = ROOT / "documents" / "uploads"
    up.mkdir(parents=True, exist_ok=True)
    dst = up / name
    i = 2
    while dst.exists():
        dst = up / f"{Path(name).stem} {i}{Path(name).suffix}"
        i += 1
    dst.write_bytes(await f.read())
    r = await asyncio.to_thread(jh.set_base_resume, str(dst))
    _RESP_CACHE.pop("agents", None)
    return {"ok": r.get("ok"), "message": (f"New resume saved ✓ ({dst.name}). " + (r.get("note") or "")) if r.get("ok") else r.get("message")}


# ---- Oct 24: check a pasted job against __OWNER__'s resume BEFORE making a custom resume / cover letter ----
@router.get("/jobs/fit-checks")
def jobs_fit_checks():
    from shared import job_fit
    return {"rows": list(reversed(job_fit.pending()))}


@router.post("/jobs/fit-check")
async def jobs_fit_check(body: dict):
    import asyncio
    from shared import job_hunt as jh, job_fit
    company = (body.get("company") or "").strip()
    desc = (body.get("description") or "").strip()
    if not company or len(desc) < 80:
        return {"ok": False, "message": "Add the company name and paste the full job description."}
    if not jh.base_resume():
        await asyncio.to_thread(jh.adopt_uploaded_resume)
    try:
        return await asyncio.wait_for(asyncio.to_thread(job_fit.check, company, (body.get("title") or "").strip(), desc,
                                                        (body.get("link") or "").strip()), 120)
    except Exception as e:
        return {"ok": False, "message": f"The check couldn't finish ({type(e).__name__}) — please try again."}


@router.post("/jobs/fit-check-job")
async def jobs_fit_check_job(body: dict):
    """Oct 24: run the detailed fit check on a job the Career Agent found / prepared, and show it on that job."""
    import asyncio
    from shared import job_fit
    try:
        r = await asyncio.wait_for(asyncio.to_thread(job_fit.attach, str(body.get("job_id") or "")), 120)
    except Exception as e:
        r = {"ok": False, "message": f"The check couldn't finish ({type(e).__name__}) — try again."}
    _RESP_CACHE.pop("agents", None)
    return r


@router.post("/jobs/fit-check/decide")
async def jobs_fit_decide(body: dict):
    """action: continue (make the tailored resume / cover letter) or delete (not a fit)."""
    from shared import job_fit
    action = "delete" if body.get("action") == "delete" else "continue"
    r = job_fit.decide(body.get("id") or "", action)
    if not r.get("ok") or action == "delete":
        return r
    c = r["check"]
    want = body.get("want") if body.get("want") in ("both", "resume", "cover") else "both"
    note = (f"verdict {c['verdict'].upper()}, meets {c['count']['met']} of {c['count']['total']} key requirements. "
            f"Meets: {'; '.join(x['item'] for x in c['met'][:8]) or 'none'}. Missing: {'; '.join(x['item'] for x in c['missing'][:8]) or 'none'}.")
    out = _start_custom(c["company"], c.get("title") or "", c["description"], want, note, c.get("link") or "")
    try:
        from shared import job_hunt as _jhx
        d_ = _jhx.leads()
        if out.get("id") in d_:
            d_[out["id"]].update(fitcheck=job_fit._brief(c), fit=c["verdict"], fit_why=c.get("summary", "")[:600])
            _jhx._save_leads(d_)
    except Exception:
        pass
    _RESP_CACHE.pop("agents", None)
    return out


@router.get("/jobs/custom")
def jobs_custom_list():
    from shared import job_hunt as jh
    docs = (ROOT / "documents").resolve()
    rel = lambda p: str(Path(p).resolve().relative_to(docs)) if p else None
    rows = []
    leads_ = jh.leads()
    for r in reversed([x for x in jh.custom_list() if not x.get("hidden")][-10:]):   # Oct 24: "Remove" hides a row
        res = r.get("resume_pdf")
        cur = (leads_.get(r.get("id")) or {}).get("resume")          # Oct 24: the PDF made later by Word, when there is one
        if cur and str(cur).endswith(".pdf") and Path(cur).exists():
            res = cur
        cov = r.get("cover_pdf")
        curc = (leads_.get(r.get("id")) or {}).get("cover_letter")
        if curc and str(curc).endswith(".pdf") and Path(curc).exists():
            cov = curc
        rows.append({**r, "resume_rel": _rel_docs(res), "cover_rel": _rel_docs(cov),
                     "link": r.get("link") or (leads_.get(r.get("id")) or {}).get("link") or "",
                     "applied": (leads_.get(r.get("id")) or {}).get("status") == "applied"})   # Oct 25: "I applied to this"
    b = jh.base_resume()
    return {"rows": rows, "base_resume": b.name if b else None}


@router.post("/jobs/custom/hide")
def jobs_custom_hide(body: dict):
    """Oct 24: "Remove" on a custom resume row — takes it off the list (the files themselves stay where they are)."""
    from shared import job_hunt as jh
    rows = jh.custom_list()
    for r in rows:
        if r.get("id") == body.get("id"):
            r["hidden"] = True
    jh.custom_save(rows)
    return {"ok": True, "message": "Removed from the list — the files stay where they are."}


@router.post("/jobs/custom")
async def jobs_custom(body: dict):
    """__OWNER__ pasted a job description: the Career Agent makes CompanyName_Resume.pdf and/or CompanyName_CoverLetter.pdf."""
    import asyncio
    from shared import job_hunt as jh
    company = (body.get("company") or "").strip()
    desc = (body.get("description") or "").strip()
    want = body.get("want") if body.get("want") in ("both", "resume", "cover") else "both"
    if not company or len(desc) < 80:
        return {"ok": False, "message": "Add the company name and paste the full job description."}
    if not jh.base_resume():
        await asyncio.to_thread(jh.adopt_uploaded_resume)
        if not jh.base_resume():
            return {"ok": False, "message": "Upload your resume first (Upload new resume)."}
    return _start_custom(company, (body.get("title") or "").strip(), desc, want, body.get("fit_note") or "",
                         (body.get("link") or "").strip())


def _start_custom(company: str, title: str, desc: str, want: str, fit_note: str = "", link: str = "") -> dict:
    import asyncio
    from shared import job_hunt as jh
    body = {"title": title}
    r = jh.custom_new(company, title, desc, want, link)
    jid = r["id"]
    parts = {"both": "a tailored resume copy (resume_tailor) AND a cover letter (cover_letter_write)",
             "resume": "a tailored resume copy (resume_tailor) only — no cover letter",
             "cover": "a cover letter (cover_letter_write) only — no resume changes"}[want]
    request = (f"__OWNER__ pasted a job description and wants {parts} for it. job_id = {jid} (company: {company}, title: "
               f"{body.get('title') or 'see description'}). Read his resume (resume_read) and the description (job_detail "
               f"with job_id {jid}), then make it now. Tailor honestly: reword, reorder and emphasize what's true and matches "
               f"the description — never invent experience, skills, certifications, dates or degrees. Finish with 2-3 lines: "
               f"how well he fits (strong/good/maybe/weak and why) and what you changed."
               + (f" __OWNER__ already checked his fit for this job: {fit_note} Emphasize the requirements he meets; never "
                  f"claim the ones he's missing." if fit_note else ""))

    async def go():
        answer = ""
        try:
            S = await asyncio.to_thread(_load_specialists)
            res = await asyncio.to_thread(S.run_specialist, "career_agent", request)
            answer = res.get("answer", "")
        except Exception as e:
            answer = f"{type(e).__name__}: {e}"
        await asyncio.to_thread(jh.custom_finish, jid, answer)
        _RESP_CACHE.pop("agents", None)
    asyncio.create_task(go())
    return {"ok": True, "id": jid, "message": "Working on it — about 2 minutes. The download buttons appear below when it's done."}


_PREPARING: dict[str, float] = {}
_PREP_LOCK = None


def _rel_docs(pth):
    """A file's path for the download links: inside documents/, or "@resumes/<name>" for Downloads → Resume/CoverLetters."""
    try:
        if not pth or not Path(pth).exists():
            return None
        from shared import job_hunt as _jh
        if Path(pth).resolve().parent == _jh.export_folder().resolve():
            return "@resumes/" + Path(pth).name
        return str(Path(pth).resolve().relative_to((ROOT / "documents").resolve()))
    except Exception:
        return None


@router.post("/jobs/prepare")
async def jobs_prepare(body: dict):
    """Oct 24: "Make my resume + cover letter" on a reviewed job — the Career Agent makes that job's tailored resume copy
    and cover letter now (honest rewording only). When done the job becomes Ready to submit (download buttons)."""
    import asyncio
    import time as _t
    from shared import job_hunt as jh
    jid = str(body.get("id", ""))
    job = jh.leads().get(jid)
    if not job:
        return {"ok": False, "message": "That job isn't in the list anymore."}
    if _t.time() - _PREPARING.get(jid, 0) < 600:
        return {"ok": True, "message": "Already working on it — about 2 minutes."}
    _PREPARING[jid] = _t.time()
    fc = job.get("fitcheck") or {}
    have = "; ".join(m.get("item", "") for m in (fc.get("met") or [])[:6])
    gaps = "; ".join(m.get("item", "") for m in ((fc.get("partly") or []) + (fc.get("missing") or []))[:6])
    request = (f"__OWNER__ wants a tailored resume copy (resume_tailor) AND a cover letter (cover_letter_write) for job_id {jid} "
               f"({job.get('title')} at {job.get('company')}). Read his resume (resume_read) and the job (job_detail with "
               f"job_id {jid}), then make both now. Tailor honestly: reword, reorder and emphasize what's true and matches the "
               f"posting — never invent or inflate anything, never change titles, employers, dates, education or "
               f"certifications, and keep every edited paragraph about the same length (the layout has fixed line heights)."
               + (f" From his fit check — he meets: {have}." if have else "")
               + (f" Gaps (never claim these): {gaps}." if gaps else "")
               + " Finish with one line on what you emphasized.")

    async def go():
        global _PREP_LOCK
        if _PREP_LOCK is None:
            _PREP_LOCK = asyncio.Semaphore(1)        # Oct 24: one job at a time (13 at once flooded Word)
        try:
            async with _PREP_LOCK:
                cur = jh.leads().get(jid) or {}
                if not (cur.get("resume") or cur.get("resume_docx")):        # resume already made → only the letter
                    S = await asyncio.to_thread(_load_specialists)
                    await asyncio.to_thread(S.run_specialist, "career_agent", request)
                cur = jh.leads().get(jid) or {}
                if cur.get("status") != "ready" and (cur.get("resume") or cur.get("resume_docx")):
                    await asyncio.to_thread(jh.auto_cover_letter, jid)       # Oct 24: curated letter from his real resume
                try:                                                        # PDFs now, not at the next background pass
                    await asyncio.to_thread(jh.make_job_pdfs, jid)
                except Exception:
                    pass                                                    # the background step retries
        except Exception:
            import logging; logging.getLogger(__name__).exception("jobs_prepare failed")
        finally:
            _PREPARING.pop(jid, None)
            _RESP_CACHE.pop("agents", None)
    asyncio.create_task(go())
    ahead = len(_PREPARING) - 1
    return {"ok": True, "message": ("Working on it — usually under a minute." if ahead <= 0 else
                                    f"In line — {ahead} job{'s' if ahead != 1 else ''} ahead of this one, about a minute each.")
            + " The Preview and Download buttons appear right on this job when it's done."}


@router.post("/jobs/deliver")
async def jobs_deliver(body: dict, request: Request):
    """Oct 24: "Download to Resume/CoverLetters" on the Mac — MOVES this job's resume + cover letter PDFs into
    Downloads → Resume/CoverLetters (one copy only; the job then points at them there) and shows them in Finder.
    From the phone it answers local=False and the page downloads a .zip to the phone instead."""
    import asyncio
    import subprocess
    from shared import job_hunt as jh
    from bridge.jarvis_bridge.routes_docs import _own_addresses
    host = (request.client.host if request.client else "") or ""
    if host not in _own_addresses():
        return {"ok": True, "local": False}
    jid = str(body.get("id", ""))
    moved = await asyncio.to_thread(jh.export_job, jid)
    job = jh.leads().get(jid) or {}
    names = [Path(str(job.get(k))).name for k in ("resume", "cover_letter") if str(job.get(k, "")).endswith(".pdf")]
    try:
        first = next(str(job.get(k)) for k in ("resume", "cover_letter") if str(job.get(k, "")).endswith(".pdf"))
        __import__("shared.kit", fromlist=["x"]).open_path(first, reveal=True)
    except Exception:
        pass
    _RESP_CACHE.pop("agents", None)
    if not names:
        return {"ok": False, "local": True, "message": "The PDFs aren't ready yet — give it a minute."}
    return {"ok": True, "local": True, "moved": moved,
            "message": ("Moved to Downloads → Resume/CoverLetters: " if moved else "Already in Downloads → Resume/CoverLetters: ")
            + " and ".join(names) + " (opened in Finder)."}


_REVIEWING = {"on": False}


@router.post("/jobs/review-now")
async def jobs_review_now():
    """Career Agent rates every new job's fit (strong/good/maybe/weak + reasons) right now, in the background."""
    import asyncio
    from shared import job_hunt as jh
    n = len(jh.new_leads(100))
    if not n:
        return {"ok": True, "message": "No new jobs to review."}
    if _REVIEWING["on"]:
        return {"ok": True, "message": "Already reviewing — the card shows WORKING."}
    _REVIEWING["on"] = True
    request = (f"Review EVERY new LinkedIn job now ({n} of them): use jobs_new, read each one's description with job_detail, "
               "compare it with __OWNER__'s resume (resume_read) and save your honest verdict with job_fit_save (strong / good / "
               "maybe / weak + the reasons: what he meets and what he doesn't). For the best 1-2 strong fits, also make the "
               "tailored resume copy and cover letter so they're ready for him — __OWNER__ PREFERS REMOTE jobs, so pick remote "
               "ones first (work_type); a hybrid / on-site job only if it's clearly the strongest fit. Finish with a short list: each job, its verdict, why.")

    async def go():
        try:
            S = await asyncio.to_thread(_load_specialists)
            await asyncio.to_thread(S.run_specialist, "career_agent", request)
        except Exception:
            pass
        finally:
            _REVIEWING["on"] = False
            _RESP_CACHE.pop("agents", None)
    asyncio.create_task(go())
    return {"ok": True, "message": f"Reviewing {n} jobs now — the card shows WORKING; verdicts appear under “Jobs reviewed” (a few minutes)."}


@router.get("/jobs/revisions")
def jobs_revisions():
    from shared import job_hunt as jh
    return jh.revisions()


@router.post("/jobs/revise")
async def jobs_revise(body: dict):
    """__OWNER__'s notes on a resume / cover letter: remake it with his notes, or scrap it and start over (old versions kept)."""
    import asyncio
    from shared import job_hunt as jh
    jid = str(body.get("id") or "")
    note = (body.get("note") or "").strip()
    mode = body.get("mode") or "revise"
    if mode != "scrap" and len(note) < 3:
        return {"ok": False, "message": "Write what you'd like changed first."}
    if (jh.revisions().get(jid) or {}).get("status") == "working":
        return {"ok": False, "message": "Already remaking this one — give it a couple of minutes."}
    r = await asyncio.to_thread(jh.start_revision, jid, note or "(no reason given)", mode, body.get("what") or "both")
    if not r.get("ok"):
        return r

    async def go():
        answer = ""
        try:
            S = await asyncio.to_thread(_load_specialists)
            res = await asyncio.to_thread(S.run_specialist, "career_agent", r["request"])
            answer = res.get("answer", "")
        except Exception as e:
            answer = f"{type(e).__name__}: {e}"
        await asyncio.to_thread(jh.finish_revision, jid, answer)
        _RESP_CACHE.pop("agents", None)
    asyncio.create_task(go())
    return {"ok": True, "message": ("Scrapping it and starting fresh" if mode == "scrap" else "Remaking it with your notes")
            + " — about 2 minutes. The old version is kept in that job's “older versions” folder."}


@router.post("/jobs/search-now")
async def jobs_search_now():
    import asyncio
    from shared import job_hunt as jh
    r = await asyncio.to_thread(jh.start_hunt)
    _RESP_CACHE.pop("agents", None)
    return r


@router.post("/tickets/decide")
async def tickets_decide(body: dict):
    """__OWNER__'s Yes (add the game to his Apple Calendar with the Ticketmaster link) or No (remove it from the card)."""
    import asyncio
    from shared import tampa_tickets as tt
    r = await asyncio.to_thread(tt.decide, body.get("id", ""), bool(body.get("approve")))
    if r.get("ok") and body.get("approve"):
        from bridge.jarvis_bridge import scheduler
        scheduler._cal_last = 0.0
    _RESP_CACHE.pop("agents", None)       # the card updates right away
    return r


@router.post("/calendar/decide")
async def calendar_decide(body: dict):
    """__OWNER__ approves (adds to his main Apple Calendar) or skips an event Jarvis found in his email."""
    import asyncio
    from shared import calendar_book as cb
    r = await asyncio.to_thread(cb.decide, body.get("id", ""), bool(body.get("approve")))
    if r.get("ok") and body.get("approve"):
        from bridge.jarvis_bridge import scheduler
        scheduler._cal_last = 0.0      # refresh the "today" list soon
    return r


_LEADS_VIEW: dict = {"mtime": None, "insights": None, "rows": None}


@router.get("/leads/list")
async def leads_list():
    """Read-only view of the Lead Tracker for the dashboard. Re-reads the file whenever it changes on disk
    (Jarvis adds or __OWNER__ edits/saves in Excel), plus Jarvis's score, flood and listing checks."""
    import asyncio
    from shared import leads_book as lb
    try:
        mtime = lb.BOOK.stat().st_mtime
    except FileNotFoundError:
        return {"ok": False, "message": f"Can't find {lb.BOOK.name} in your Downloads folder."}
    ins_path = DATA / "re_insights.json"
    ins_m = ins_path.stat().st_mtime if ins_path.exists() else 0
    if _LEADS_VIEW["rows"] is None or _LEADS_VIEW["mtime"] != mtime or _LEADS_VIEW["insights"] != ins_m:
        def build():
            from shared import re_insights as ri
            data = lb.read(limit=2000)
            ins = {r["row"]: r for r in (_json(ins_path, {}).get("ranked", []) + _json(ins_path, {}).get("excluded", []))}
            fc, mc = ri._flood_cache(), ri._mls_cache()
            rows = []
            for l in data["leads"]:
                k = ri._key(l)
                deal = ri.deal_metrics(l)
                i = ins.get(l["row"], {})
                f = fc.get(k) or {}
                m = mc.get(k) or {}
                rows.append({
                    "row": l["row"], "property": l.get("property"), "city_county": l.get("city_county"),
                    "type": l.get("property_type"), "units": l.get("units"), "owner": l.get("owner_name"),
                    "phone": l.get("owner_phone"), "email": l.get("owner_email"), "mailing": l.get("owner_mailing_address"),
                    "years_owned": l.get("years_owned"), "mortgage": l.get("mortgage_status"), "status": l.get("status"),
                    "date_contacted": str(l.get("date_contacted") or "")[:10] or None, "source": l.get("source"),
                    "asking_price": l.get("asking_price"), "buyer": l.get("buyer_assigned"), "notes": l.get("notes"),
                    "score": i.get("score"), "why": i.get("why", []),
                    "flood": f.get("zone") or ri._flood(l, fc), "listing": m.get("status") or "not checked yet",
                    "listing_link": m.get("link"), "deal": deal["summary"], "missing": deal["missing"],
                    "cap_rate": deal["metrics"].get("cap_rate"), "dscr": deal["metrics"].get("dscr"),
                    "noi": deal["metrics"].get("noi"), "cash_on_cash": deal["metrics"].get("cash_on_cash"),
                })
            return rows
        _LEADS_VIEW["rows"] = await asyncio.to_thread(build)
        _LEADS_VIEW["mtime"], _LEADS_VIEW["insights"] = mtime, ins_m
    return {"ok": True, "file": lb.BOOK.name, "saved": time.strftime("%b %-d, %-I:%M %p", time.localtime(mtime)),
            "rows": _LEADS_VIEW["rows"]}


@router.post("/leads/decide-all")
async def leads_decide_all(body: dict):
    """Approve (or reject) every change waiting for __OWNER__'s OK on the Lead Tracker, one at a time (backup before each)."""
    import asyncio
    from shared import leads_book
    ok, failed = 0, []
    for p in leads_book.pending():
        try:
            await asyncio.to_thread(leads_book.decide, p["id"], bool(body.get("approve")), body.get("reason") or "")
            ok += 1
        except leads_book.LeadsError as e:
            failed.append(f"row {p.get('row')}: {e}")
            break
    msg = (f"{'Approved' if body.get('approve') else 'Rejected'} {ok} change{'s' if ok != 1 else ''}."
           + (f" Stopped: {failed[0]}" if failed else ""))
    return {"ok": not failed, "message": msg}


@router.get("/leads/pending-preview")
async def leads_pending_preview():
    """Every change waiting for __OWNER__'s OK, shown as the affected rows of the Lead Tracker — before and after."""
    import asyncio
    from shared import leads_book as lb

    def build():
        leads = {l["row"]: l for l in lb.read(limit=2000)["leads"]}
        base = ["property", "city_county", "property_type", "units", "owner_name", "status"]
        items, fields = [], list(base)
        for p in lb.pending():
            row = p.get("row")
            cur = leads.get(row, {}) if row else {}
            before = {f: cur.get(f) for f in base}
            after = dict(before)
            changed = []
            if p["kind"] == "change":
                if p["field"] not in fields:
                    fields.append(p["field"])
                before[p["field"]] = p.get("old")
                after[p["field"]] = p.get("new")
                changed = [p["field"]]
            elif p["kind"] == "remove":
                after = {f: None for f in before}
                changed = list(base)
            items.append({"id": p["id"], "kind": p["kind"], "row": row, "reason": p.get("reason", ""),
                          "before": before, "after": after, "changed": changed,
                          "still_matches": (not row) or str(cur.get("property")) == str(p.get("property"))})
        labels = {f: lb.FIELDS.get(lb.COL.get(f), f) for f in fields}
        nice = {"property": "Property", "city_county": "City / County", "property_type": "Type", "units": "Units",
                "owner_name": "Owner", "status": "Status"}
        return {"items": items, "fields": fields,
                "labels": {f: nice.get(f, f.replace("_", " ").title()) for f in fields}}
    return await asyncio.to_thread(build)


@router.post("/leads/discuss")
async def leads_discuss(body: dict):
    """__OWNER__ talks with the Real Estate Analyst about one waiting change (what it is, why, alternatives).
    The analyst can look things up and, if __OWNER__ asks, suggest a different change (which also waits for his OK)."""
    import asyncio
    from shared import leads_book as lb
    item = next((p for p in lb.pending() if p["id"] == body.get("id")), None)
    q = (body.get("question") or "").strip()
    if not q:
        return {"ok": False, "answer": "Type a question first."}
    path = DATA / "leads_discussions.json"
    talks = _json(path, {})
    thread = talks.get(body.get("id"), [])
    if item:
        desc = (f"Change row {item.get('row')} ({item.get('property')}) field '{item.get('field')}': "
                f"{item.get('old')!r} -> {item.get('new')!r}" if item["kind"] == "change"
                else f"Remove row {item.get('row')} ({item.get('property')})" if item["kind"] == "remove"
                else "Repair the formulas in the empty rows")
        ctx = f"THE CHANGE THE OWNER IS ASKING ABOUT (waiting for his OK): {desc}. Reason given: {item.get('reason')}"
    else:
        ctx = "(That change was already decided or no longer exists.)"
    convo = "".join(f"\n__OWNER__: {t['q']}\nYou: {t['a']}" for t in thread[-6:])
    request = (f"{ctx}\n\n__OWNER__ is reviewing this change on his dashboard and wants to discuss it with you."
               f"{(' Earlier in this conversation:' + convo) if convo else ''}\n\n__OWNER__ now says: {q}\n\n"
               "Answer him directly and plainly (a few sentences). Look up the row with leads_read if useful. Explain what "
               "the change does and why, honestly — including if it might be wrong. If he asks for a different change, "
               "make it a new suggestion with leads_propose_change (it will also wait for his OK) and say so. Never change "
               "the file directly.")
    try:
        S = await asyncio.to_thread(_load_specialists)
        r = await asyncio.to_thread(S.run_specialist, "real_estate_analyst", request)
        ans = r.get("answer") or "(no answer)"
    except Exception as e:
        ans = f"The analyst couldn't answer just now ({type(e).__name__})."
    thread.append({"q": q, "a": ans, "at": time.strftime("%Y-%m-%d %H:%M")})
    talks[body.get("id")] = thread[-20:]
    path.write_text(json.dumps(talks, indent=1))
    return {"ok": True, "answer": ans, "thread": thread}


@router.get("/leads/discuss/{cid}")
async def leads_discussion(cid: str):
    return {"thread": _json(DATA / "leads_discussions.json", {}).get(cid, [])}


# ---- Documenter: the team at a glance (right now / done today / rest of today) ----

_JOB_AGENT = {"morning briefing": "jarvis", "video drafts": "social_media_manager", "weekly summary": "documentor",
              "monthly owner reports": "ads_strategist", "weekly ads deep dive": "ads_strategist",
              "market study": "swing_trader", "property hunt": "real_estate_analyst"}
_JOB_WHAT = {"morning briefing": "Team briefs Jarvis 8:00–8:55, your briefing at 9:00",
             "video drafts": "Makes the morning's 3 video drafts", "weekly summary": "Writes the weekly summary",
             "monthly owner reports": "Drafts the monthly owner reports", "weekly ads deep dive": "Weekly Google Ads deep dive",
             "market study": "Studies today's market news and strategy", "property hunt": "Daily property hunt (tax rolls + flood + listings)"}


@router.get("/team")
async def team_overview():
    import asyncio
    return await asyncio.to_thread(_team_overview)


def _team_overview() -> dict:
    from datetime import datetime, timedelta
    names = {k: t for k, t, _, _ in AGENTS}
    names["jarvis"] = "Jarvis"
    now = time.time()
    today = time.strftime("%Y-%m-%d")

    # 1. right now
    running = _json(LOGS / "specialists_running.json", {})
    now_rows = []
    for key, title, _, _ in _active_agents():
        live = running.get(key)
        doing = None
        if live and now - live.get("started", 0) < 900:
            doing = {"what": _short(live.get("request", ""), 220), "for_min": int((now - live["started"]) / 60)}
        if key == "real_estate_analyst" and _SCAN.get("running"):
            from shared import property_scan as _ps
            doing = {"what": "Property scan — " + (_ps.PROGRESS.get("step") or "starting")
                             + (f" ({_ps.PROGRESS['detail']})" if _ps.PROGRESS.get("detail") else ""),
                     "for_min": int((now - _SCAN.get("started", now)) / 60)}
        if key == "social_media_manager" and not doing:
            try:
                from bridge.jarvis_bridge import video_jobs
                if video_jobs.busy():
                    doing = {"what": video_jobs.status_text().replace("Yes, sir — ", ""), "for_min": None}
            except Exception:
                pass
        now_rows.append({"key": key, "agent": title, "working": bool(doing), **(doing or {"what": "Idle — waiting for the next task"})})

    # 2. done today (from the records — nothing invented)
    done = {k: [] for k, _, _, _ in AGENTS}
    for r in _jsonl(LOGS / "specialists.jsonl"):
        if str(r.get("ts", "")).startswith(today) and r.get("key") in done:
            acts = [a for a in (r.get("actions_taken") or [])]
            done[r["key"]].append({"time": r["ts"][11:16], "what": _short(r.get("request", ""), 160),
                                   "result": _short(r.get("answer", ""), 260),
                                   "actions": sorted(set(acts))})
    for r in _jsonl(LOGS / "social_posts.jsonl"):
        if str(r.get("ts", "")).startswith(today) and not r.get("test"):
            done["social_media_manager"].append({"time": r["ts"][11:16], "what": f"Posted “{r.get('title')}” to TikTok and YouTube", "result": "", "actions": []})
    decided: dict = {}
    for r in _jsonl(LOGS / "leads_changes.jsonl"):
        if not str(r.get("ts", "")).startswith(today):
            continue
        if r.get("change"):
            if str(r["change"]).startswith("approved"):
                continue          # the matching "you approved …" line below says it
            done["real_estate_analyst"].append({"time": r["ts"][11:16], "what": _short(f"the Lead Tracker: {r['change']}", 160), "result": "", "actions": []})
        elif r.get("decision"):
            decided.setdefault((r["ts"][:16], r["decision"]), []).append(r)
    for (ts, dec), rs in decided.items():
        kinds = {x.get("kind") for x in rs}
        what = ("formula repair" if kinds == {"formula_repair"} else
                f"{len(rs)} suggested change{'s' if len(rs) > 1 else ''}" + (f" ({rs[0].get('field')})" if len({x.get('field') for x in rs}) == 1 and rs[0].get("field") else ""))
        done["real_estate_analyst"].append({"time": ts[11:16], "what": f"You {dec} {what} to the Lead Tracker", "result": "", "actions": []})
    sc = _json(DATA / "property_scan" / "last_scan.json", {})
    if str(sc.get("finished", "")).startswith(today):
        done["real_estate_analyst"].append({"time": sc["finished"][11:16], "what": f"Property scan finished: {len(sc.get('added', []))} new properties added",
                                            "result": "; ".join(sc.get("errors", [])[:1]), "actions": []})
    em = [r for r in _jsonl(LOGS / "email_actions.jsonl") if str(r.get("ts", "")).startswith(today)]
    if em:
        arch = sum(1 for r in em if r.get("action") == "archive")
        lab = sum(1 for r in em if r.get("action") == "label")
        tr = sum(1 for r in em if r.get("action") == "trash")
        done["executive_assistant"].append({"time": em[-1]["ts"][11:16], "what": f"Inbox: {arch} promotions archived, {lab} emails labeled"
                                            + (f", {tr} moved to Trash (you asked)" if tr else ""), "result": "", "actions": []})
    for r in _jsonl(LOGS / "calendar_changes.jsonl"):
        if str(r.get("ts", "")).startswith(today):
            done["executive_assistant"].append({"time": r["ts"][11:16], "what": _short("Calendar: " + r.get("action", "").replace("_", " ") + " — "
                                                + str(r.get("title") or r.get("calendar") or ""), 160), "result": "", "actions": []})
    for r in _jsonl(LOGS / "ads_changes.jsonl"):
        if str(r.get("ts", "")).startswith(today):
            done["ads_strategist"].append({"time": r["ts"][11:16], "what": _short("Fixed ad wording: " + str(r.get("summary") or r.get("reason") or ""), 160), "result": "", "actions": []})
    done_rows = [{"key": k, "agent": names[k], "items": sorted(v, key=lambda x: x["time"])} for k, v in done.items()]

    # 3. rest of today (and first thing tomorrow)
    later, tomorrow = [], []
    end_today = datetime.now().replace(hour=23, minute=59, second=59)
    tom_end = end_today + timedelta(days=1)
    jobs = _json(__import__("shared.kit", fromlist=["x"]).hermes_home() / "cron" / "jobs.json", {})
    jobs = jobs.get("jobs", jobs) if isinstance(jobs, dict) else jobs
    for j in jobs or []:
        if not j.get("enabled", True) or not j.get("next_run_at"):
            continue
        try:
            t = datetime.fromisoformat(j["next_run_at"]).astimezone().replace(tzinfo=None)
        except Exception:
            continue
        nm = str(j.get("name", "")).replace("Jarvis ", "")
        row = {"time": t.strftime("%-I:%M %p"), "sort": t.strftime("%H:%M"), "agent": names.get(_JOB_AGENT.get(nm, ""), "Jarvis"),
               "what": _JOB_WHAT.get(nm, nm)}
        if t <= end_today:
            later.append(row)
        elif t <= tom_end:
            tomorrow.append(row)
    try:
        from shared import video_studio as vs
        for v in vs.scheduled_posts():
            t = datetime.fromtimestamp(v["post_at"]) if v.get("post_at") else None
            if t and t <= end_today:
                later.append({"time": t.strftime("%-I:%M %p"), "sort": t.strftime("%H:%M"), "agent": "Social Media Manager",
                              "what": f"Posts “{v.get('title')}” to TikTok and YouTube"})
            elif t and t <= tom_end:
                tomorrow.append({"time": t.strftime("%-I:%M %p"), "sort": t.strftime("%H:%M"), "agent": "Social Media Manager",
                                 "what": f"Posts “{v.get('title')}” to TikTok and YouTube"})
    except Exception:
        pass
    later.append({"time": "11:55 PM", "sort": "23:55", "agent": "Documenter", "what": "Writes today's team journal"})
    for (h, m), (k, _) in zip([(8, 0), (8, 8), (8, 16), (8, 24), (8, 32), (8, 48)],
                               [("executive_assistant", 0), ("ads_strategist", 0), ("swing_trader", 0),
                                ("social_media_manager", 0), ("real_estate_analyst", 0), ("documentor", 0)]):
        tomorrow.append({"time": f"{h}:{m:02d} AM", "sort": f"{h:02d}:{m:02d}", "agent": names[k], "what": "Briefs Jarvis for your 9:00 briefing"})
    ongoing = [
        {"agent": "Coordinator", "what": "Checks for urgent email every 10 min (quiet 10pm–7am), replies-waiting list every 15 min, "
                                              "and new email for calendar events every 30 min"},
        {"agent": "Ads Strategist", "what": "Refreshes today's Google Ads numbers every 5 min; Google's recommendations every 6 hours"},
        {"agent": "Social Media Manager", "what": "Posts approved videos at their slot; checks they went live; refreshes views every 30 min"},
        {"agent": "Real Estate Analyst", "what": "Re-ranks the Lead Tracker every hour; FEMA flood + listing checks once a day"},
    ]
    later = [r for r in later if r["sort"] >= time.strftime("%H:%M")]
    return {"updated": time.strftime("%-I:%M %p"), "now": now_rows, "today": done_rows,
            "later": sorted(later, key=lambda r: r["sort"]), "tomorrow": sorted(tomorrow, key=lambda r: r["sort"])[:14],
            "ongoing": ongoing}


# ---- Documenter: needs-you list, system health, open items, history search, weekly scorecard ----

@router.get("/needs-you")
async def needs_you():
    """Everything waiting on __OWNER__, from every agent, in one list. Each item says which window opens it."""
    import asyncio
    items = await asyncio.to_thread(_cached_resp, "needs", 15, needs_you_items)
    return {"count": len(items), "items": items}


def needs_you_items() -> list[dict]:
    from shared import history

    def build():
        out = []
        drafts = [_json(p, {}) for p in (ROOT / "social" / "drafts").glob("*/draft.json")]
        for d in sorted([d for d in drafts if d.get("status") == "pending_review"], key=lambda d: d.get("created", "")):
            out.append({"agent": "Social Media Manager", "text": f"Review video: “{d.get('title')}”", "open": "video", "ref": d.get("id")})
        # every evening from 6pm: are tomorrow's 3 posting slots filled?
        if time.localtime().tm_hour >= 18:
            tmr = time.strftime("%Y-%m-%d", time.localtime(time.time() + 86400))
            booked = [d for d in drafts if d.get("status") == "scheduled" and d.get("post_at")
                      and time.strftime("%Y-%m-%d", time.localtime(float(d["post_at"]))) == tmr]
            from shared import video_studio as _vs
            per_day = len(_vs.post_slots())
            if len(booked) < per_day:
                waiting = sum(1 for d in drafts if d.get("status") == "pending_review")
                out.append({"agent": "Social Media Manager",
                            "text": f"Only {len(booked)} of {per_day} videos are lined up for tomorrow — " +
                                    (f"approve {min(waiting, per_day - len(booked))} waiting for review" if waiting else "ask Jarvis to make more"),
                            "open": "video", "ref": None})
        try:
            from shared import market_weekend as _mwk
            n_props = len(_mwk.pending())
            if n_props:
                out.append({"agent": "Market Analyst", "text": f"{n_props} money-rule suggestion{'s' if n_props != 1 else ''} to approve or decline",
                            "open": "market", "ref": "weekend"})
        except Exception:
            pass
        try:                                   # Oct 24: YouTube Analytics (Studio's numbers) — one-time sign-in
            from shared import youtube_analytics as _ya
            if not _ya.connected():
                out.append({"agent": "Social Media Manager", "text": "Connect YouTube Analytics so view counts match YouTube Studio — on your Mac, tap here (or open 127.0.0.1:8765/api/social/youtube/connect) and sign in to the social page Google account.",
                            "open": "url", "ref": "/api/social/youtube/connect"})
        except Exception:
            pass
        try:
            from shared import tiktok_official as _tto
            why = _tto.renewal_needed()
            if why:
                out.append({"agent": "Social Media Manager", "text": why + " On your Mac, tap here (or open 127.0.0.1:8765/api/social/tiktok/connect) and sign in to your TikTok account.",
                            "open": "url", "ref": "/api/social/tiktok/connect"})
        except Exception:
            pass
        try:
            from shared import agenda as _ag
            for t in _ag.tasks():
                if t["status"] == "reminding":
                    out.append({"agent": "Calendar", "text": f"Reminder: {t['title']}", "open": "calendar", "ref": t["id"]})
                elif t["status"] == "failed":
                    out.append({"agent": "Calendar", "text": f"{_ag.AGENT_NAMES.get(t['agent'], t['agent'])} couldn't finish: {t['title']}",
                                "open": "calendar", "ref": t["id"]})
        except Exception:
            pass
        try:
            from shared import voicemail as _vmm, imessage as _imm
            for v in [v for v in _vmm.messages(50) if not v.get("heard")][:5]:
                who = v.get("name") or "Unknown caller"
                out.append({"agent": "Coordinator", "text": f"Voicemail from {who}" + (f" ({v['business']})" if v.get("business") else "")
                            + f" — call back {v.get('number') or v.get('caller_id') or '?'}: {(v.get('message') or '')[:90]}",
                            "open": "comms", "ref": v.get("id")})
        except Exception:
            pass
        from shared import leads_book
        pend = leads_book.pending()
        if pend:
            out.append({"agent": "Real Estate Analyst", "text": f"{len(pend)} change{'s' if len(pend) > 1 else ''} to the Lead Tracker waiting for your OK",
                        "open": "lead_changes", "ref": None})
        from shared import calendar_book as cb
        for p in cb.pending():
            t = p["title"] if p.get("type") == "delete_calendar" else f"Add to calendar? {p['title']} — {cb.when_text(p)}"
            out.append({"agent": "Coordinator", "text": t, "open": "agent", "ref": "executive_assistant"})
        from shared import reply_queue as rq
        for w in rq.pending():
            who = w["from"].split("<")[0].strip(' "')
            out.append({"agent": "Coordinator", "text": f"Reply? {who}: {w['subject']}",
                        "open": "reply", "ref": w["key"]})
        for r in (_json(p, {}) for p in (DATA / "owner_reports").glob("*.json")) if (DATA / "owner_reports").exists() else []:
            if r.get("status") == "ready":
                out.append({"agent": "Ads Strategist", "text": f"Review owner report: {r.get('business')} — {r.get('month')}",
                            "open": "report", "ref": r.get("id")})
        try:
            from shared import agent_state, yahoo_fantasy
            md = time.strftime("%m-%d")
            if agent_state.asleep("fantasy_football"):
                if "08-10" <= md <= "09-30":
                    out.append({"agent": "Fantasy Football", "text": "Football season is starting — wake the Fantasy Football agent?",
                                "open": "fantasy", "ref": "wake"})
            elif not yahoo_fantasy.status().get("connected"):
                out.append({"agent": "Fantasy Football", "text": "Connect your Yahoo league (one time)", "open": "fantasy", "ref": "connect"})
        except Exception:
            pass
        from shared import health
        for i in health.check()["items"]:
            if i["level"] == "problem":
                out.append({"agent": "Documenter", "text": "Problem: " + i["text"], "open": "health", "ref": None})
        for i in history._open_load() if hasattr(history, "_open_load") else []:
            if not i.get("done") and i.get("due") and i["due"] <= time.strftime("%Y-%m-%d"):   # due today or overdue only
                out.append({"agent": "Documenter", "text": f"Open item (due {i['due']}): {i['text']}", "open": "open_items", "ref": i["id"]})
        return out
    return build()


@router.get("/calendar")
async def calendar_view(start: str | None = None, days: int = 7):
    import asyncio
    from shared import agenda
    return await asyncio.to_thread(agenda.calendar, start, days)


@router.get("/calendar/skipped")
async def calendar_skipped(rid: str, day: str = ""):
    from shared import agenda
    return {"rid": rid, "skipped": agenda.is_skipped(rid, day or None)}


@router.post("/calendar/skip")
async def calendar_skip(body: dict):
    """Skip (or un-skip) one built-in job for one day. A skipped posting time also moves its booked video to the next open slot."""
    import asyncio
    from shared import agenda
    rid, day, skip = body.get("rid") or "", (body.get("day") or "")[:10], bool(body.get("skip", True))
    if not rid or not day:
        return {"ok": False, "message": "Missing which job or which day."}
    r = await asyncio.to_thread(agenda.skip_routine, rid, day, skip)
    moved = []
    if skip and rid.startswith("post_"):
        from shared import video_studio as vs
        from datetime import datetime as _dt
        import json as _jj
        slot = _dt.strptime(day + rid[5:], "%Y-%m-%d%H%M").timestamp()
        for d in vs.drafts("scheduled"):
            if d.get("post_at") and int(float(d["post_at"])) == int(slot):
                p = vs.DRAFTS / d["id"] / "draft.json"
                dd = _jj.loads(p.read_text())
                t = vs.next_slot()
                dd.update(post_at=t, post_at_text=vs._when(t), moved_for_skip=True)
                p.write_text(_jj.dumps(dd, indent=1))
                moved.append(f"“{d.get('title')}” now posts {dd['post_at_text']}")
    r["message"] = ("Skipped for that day." if skip else "Back on for that day.") + (" " + "; ".join(moved) + "." if moved else "")
    return r


@router.post("/calendar/task")
async def calendar_add(body: dict):
    from shared import agenda
    try:
        return {"ok": True, "task": agenda.add_task(body.get("title", ""), body.get("agent", ""), body.get("when", ""),
                                                    body.get("repeat", "none"))}
    except ValueError as e:
        return {"ok": False, "message": str(e)}


@router.post("/calendar/task/{tid}")
async def calendar_update(tid: str, body: dict):
    from shared import agenda
    try:
        return {"ok": True, "task": agenda.update_task(tid, **body)}
    except ValueError as e:
        return {"ok": False, "message": str(e)}


@router.delete("/calendar/task/{tid}")
async def calendar_remove(tid: str):
    from shared import agenda
    return {"ok": agenda.remove_task(tid)}


@router.get("/ui/seen")
async def ui_seen_get():
    """What __OWNER__ has already looked at (Needs you / System health), so those buttons stop looking like alerts.
    Kept on the Mac, so it's the same on the computer and the phone."""
    return _json(DATA / "ui_seen.json", {})


@router.post("/ui/seen")
async def ui_seen_set(body: dict):
    key, sig = str(body.get("key") or ""), str(body.get("sig") or "")
    if key not in ("needs", "health"):
        return {"ok": False}
    d = _json(DATA / "ui_seen.json", {})
    d[key] = sig[-20000:]
    (DATA / "ui_seen.json").write_text(json.dumps(d))
    return {"ok": True}


@router.get("/health")
async def health_check(fresh: int = 0):
    import asyncio
    from shared import health
    if fresh:
        _RESP_CACHE.pop("health", None)
    return await asyncio.to_thread(_cached_resp, "health", 20, health.check)


@router.post("/health/fix/{action}")
async def health_fix(action: str):
    import asyncio
    from shared import health
    if action == "add_found_leads":
        r = await asyncio.to_thread(health.add_found_leads)
        try:
            from bridge.jarvis_bridge import ws
            await ws.broadcast_response_final(r["message"])
        except Exception:
            pass
        return r
    return {"ok": False, "message": "Unknown fix."}


@router.get("/open-items")
async def open_items_list():
    from shared import history
    items = history._open_load()
    return {"open": [i for i in items if not i.get("done")],
            "done": sorted([i for i in items if i.get("done")], key=lambda i: i["done"], reverse=True)[:15]}


@router.post("/open-items")
async def open_items_add(body: dict):
    from shared import history
    text = (body.get("text") or "").strip()
    if not text:
        return {"ok": False, "message": "Write the item first."}
    return {"ok": True, "item": history.open_add(text, (body.get("due") or None), "__OWNER__ (dashboard)")}


@router.post("/open-items/{item_id}")
async def open_items_update(item_id: str, body: dict):
    from shared import history
    if body.get("done"):
        it = history.open_done(item_id, body.get("note") or "")
        return {"ok": bool(it)}
    items = history._open_load()
    for it in items:
        if it["id"] == item_id:
            if "due" in body:
                it["due"] = body.get("due") or None
            if body.get("text"):
                it["text"] = body["text"].strip()
            history.OPEN.write_text(json.dumps(items, indent=1))
            return {"ok": True, "item": it}
    return {"ok": False, "message": "Not found."}


@router.get("/history/search")
async def history_search(q: str = ""):
    """Search everything the team has recorded: agent jobs, journals, research, posts, the Lead Tracker changes,
    calendar changes, __OWNER__'s decisions, open items. Newest first."""
    import asyncio
    import re as _re

    def run():
        words = [w for w in _re.findall(r"\w+", q.lower()) if len(w) > 1]
        if not words:
            return []
        hits = []

        def match(text):
            t = text.lower()
            return all(w in t for w in words)
        for r in _jsonl(LOGS / "specialists.jsonl", 20000):
            if match(f"{r.get('request', '')} {r.get('answer', '')}"):
                hits.append({"when": r.get("ts", "")[:16], "source": names.get(r.get("key"), r.get("key", "")),
                             "text": _short(r.get("request", ""), 140), "detail": _short(r.get("answer", ""), 600)})
        for r in _jsonl(LOGS / "social_posts.jsonl"):
            if match(json.dumps(r)):
                hits.append({"when": r.get("ts", "")[:16], "source": "Video posted", "text": str(r.get("title")), "detail": ""})
        for r in _jsonl(LOGS / "leads_changes.jsonl"):
            if match(json.dumps(r, default=str)):
                hits.append({"when": r.get("ts", "")[:16], "source": "the Lead Tracker",
                             "text": _short(r.get("change") or f"{r.get('decision')} {r.get('kind')} row {r.get('row')} {r.get('property') or ''}", 160),
                             "detail": _short(r.get("reason", ""), 400)})
        for r in _jsonl(LOGS / "calendar_changes.jsonl"):
            if match(json.dumps(r, default=str)):
                hits.append({"when": r.get("ts", "")[:16], "source": "Calendar", "text": _short(f"{r.get('action')} {r.get('title') or r.get('calendar') or ''} {r.get('when') or ''}", 160), "detail": ""})
        from shared import decisions
        for d in decisions.all_decisions():
            if match(json.dumps(d, default=str)):
                hits.append({"when": d.get("ts", "")[:16], "source": "Your decision", "text": f"You {d.get('decision')}: {d.get('about')}",
                             "detail": (f"Your reason: {d['reason']}" if d.get("reason") else "")})
        for p in sorted((ROOT / "journal").rglob("*.md")) if (ROOT / "journal").exists() else []:
            try:
                txt = p.read_text(errors="ignore")
            except Exception:
                continue
            if match(txt):
                for para in _re.split(r"\n\s*\n", txt):
                    if match(para):
                        hits.append({"when": p.stem[-10:] if _re.search(r"\d{4}-\d{2}-\d{2}", p.stem) else time.strftime("%Y-%m-%d", time.localtime(p.stat().st_mtime)),
                                     "source": "Journal" if "briefings" not in str(p) else "Briefing", "text": p.name,
                                     "detail": _short(para.strip(), 600)})
                        break
        from shared import history
        for i in history._open_load():
            if match(i.get("text", "")):
                hits.append({"when": i.get("added", ""), "source": "Open item" + (" (done)" if i.get("done") else ""), "text": i["text"],
                             "detail": i.get("done_note", "")})
        return sorted(hits, key=lambda h: h["when"], reverse=True)[:60]
    names = {k: t for k, t, _, _ in AGENTS}
    return {"results": await asyncio.to_thread(run)}


@router.get("/scorecard")
async def scorecard():
    """Week-by-week numbers for the last 8 weeks (Mon–Sun), straight from the records."""
    import asyncio
    from datetime import date, timedelta

    def build():
        today = date.today()
        start = today - timedelta(days=today.weekday())
        weeks = [(start - timedelta(weeks=i), start - timedelta(weeks=i) + timedelta(days=6)) for i in range(7, -1, -1)]
        lab = [f"{a.strftime('%b %-d')}" for a, _ in weeks]

        def wk(dstr):
            try:
                d = date.fromisoformat(str(dstr)[:10])
            except Exception:
                return None
            for i, (a, b) in enumerate(weeks):
                if a <= d <= b:
                    return i
            return None
        posted, tt, yt = [0] * 8, [0] * 8, [0] * 8
        for p in (ROOT / "social" / "drafts").glob("*/draft.json"):
            d = _json(p, {})
            if d.get("status") == "posted":
                i = wk(d.get("posted"))
                if i is not None:
                    posted[i] += 1
                    pl = (d.get("stats") or {}).get("platforms") or {}
                    tt[i] += int((pl.get("tiktok") or {}).get("views") or 0)
                    yt[i] += int((pl.get("youtube") or {}).get("views") or 0)
        leads = [0] * 8
        import re as _re
        for r in _jsonl(LOGS / "leads_changes.jsonl"):
            m = _re.match(r"added (\d+) lead", str(r.get("change", "")))
            if m:
                i = wk(r.get("ts"))
                if i is not None:
                    leads[i] += int(m.group(1))
        jobs = [0] * 8
        for r in _jsonl(LOGS / "specialists.jsonl", 20000):
            i = wk(r.get("ts"))
            if i is not None:
                jobs[i] += 1
        ads = _json(DATA / "ads_weekly.json", {})
        return {"weeks": lab, "videos_posted": posted, "tiktok_views": tt, "youtube_views": yt, "leads_added": leads,
                "agent_jobs": jobs, "ads": ads.get("accounts", {}), "ads_updated": ads.get("updated"),
                "note": "Video views are the latest counts for the videos posted that week."}
    return await asyncio.to_thread(build)


# ---- Market Analyst: practice account graph, trades with sources, money rules, library ----

@router.get("/market/portfolio")
async def market_portfolio(acct: str = "swing"):
    import asyncio

    def build():
        from shared import trading_rules as tr, market_library as ml, trading_accounts as TA
        a = acct if acct in TA.ACCOUNTS else "swing"
        book = _json(TA.path("paper", a), TA.new_book())
        hist = tr.equity_history(a)
        start = TA.deposited(book)      # money put in: $100 start + $100 a month
        last = hist[-1] if hist else None
        equity = last["equity"] if last else book.get("cash", start) + sum(p["entry"] * p["qty"] for p in book.get("open", []))
        spy0 = next((h["spy"] for h in hist if h.get("spy")), None)
        series = [{"ts": h["ts"], "account_pct": round((h["equity"] / (h.get("deposited") or start) - 1) * 100, 2),
                   "deposited": h.get("deposited") or start,
                   "spy_pct": round((h["spy"] / spy0 - 1) * 100, 2) if spy0 and h.get("spy") else None, "equity": h["equity"]}
                  for h in hist]
        spy_ret = series[-1]["spy_pct"] if series and series[-1]["spy_pct"] is not None else None
        # Oct 22: the graph always has a line — add "now" when the last recorded point is older than 30 minutes
        if series:
            try:
                age = time.time() - time.mktime(time.strptime(series[-1]["ts"][:16], "%Y-%m-%d %H:%M"))
            except Exception:
                age = 0
            if len(series) < 2 or age > 1800:
                series.append({**series[-1], "ts": time.strftime("%Y-%m-%d %H:%M")})
        vals = {p["ticker"]: p["value"] for p in (last or {}).get("positions", [])}
        holdings = [{"ticker": p["ticker"], "value": round(vals.get(p["ticker"], p["entry"] * p["qty"]), 2),
                     "entry": p["entry"], "stop": p["stop"], "target": p["target"], "horizon": p["horizon"],
                     "opened": p["opened"]} for p in book.get("open", [])]
        cash = (last or {}).get("cash", book.get("cash", start))
        trades = []
        last_pos = (last or {}).get("positions", [])
        for p in book.get("open", []):
            snap = next((x for x in last_pos if x.get("id") == p["id"]), None) or next((x for x in last_pos if x.get("ticker") == p["ticker"]), None)
            now_px = (snap.get("price") or (snap["value"] / p["qty"] if p.get("qty") else None)) if snap else None
            pnl_now = None
            if now_px and p.get("qty"):
                pnl_now = round(((now_px - p["entry"]) if p["side"] == "long" else (p["entry"] - now_px)) * p["qty"], 2)
            trades.append({"id": p["id"], "ticker": p["ticker"], "action": "BUY" if p["side"] == "long" else "SHORT", "when": p["opened"][:16],
                           "shares": round(p["qty"], 4), "now_price": round(now_px, 2) if now_px else None, "pnl": pnl_now,
                           "pnl_pct": round(100 * pnl_now / (p["entry"] * p["qty"]), 2) if pnl_now is not None else None,
                           "price_as_of": (last or {}).get("ts"),
                           "size": round(p["entry"] * p["qty"], 2), "price": p["entry"], "status": "open", "thesis": p.get("thesis", ""),
                           "strategy": p.get("strategy", ""), "sources": _real_sources(p.get("sources")), "library": p.get("library_used", ""),
                           "fake_sources": len(p.get("sources") or []) - len(_real_sources(p.get("sources")))})
        for c in book.get("closed", []):
            trades.append({"id": c["id"], "ticker": c["ticker"], "action": "BUY" if c["side"] == "long" else "SHORT", "when": c["opened"][:16],
                           "shares": round(c["qty"], 4), "pnl_pct": round(100 * (c.get("pnl") or 0) / (c["entry"] * c["qty"]), 2) if c.get("qty") else None,
                           "size": round(c["entry"] * c["qty"], 2), "price": c["entry"], "status": "closed",
                           "closed": c["closed"][:16], "exit": c["exit"], "pnl": c["pnl"], "reason": c["reason"],
                           "thesis": c.get("thesis", ""), "strategy": c.get("strategy", ""), "sources": _real_sources(c.get("sources")),
                           "library": c.get("library_used", ""), "lesson": c.get("lesson"),
                           "fake_sources": len(c.get("sources") or []) - len(_real_sources(c.get("sources")))})
        trades.sort(key=lambda t: t["when"], reverse=True)
        r = tr.rules()
        rules_view = [{"key": k, "label": tr.PLAIN[k], "value": r[k], "suggested": k in r.get("suggested", [])}
                      for k in tr.PLAIN if k in r]
        closed = book.get("closed", [])
        realized = round(sum(c.get("pnl", 0) or 0 for c in closed), 2)
        profit = {"total": round(equity - start, 2), "pct": round((equity / start - 1) * 100, 3),
                  "closed": realized, "open": round(equity - start - realized, 2),
                  "closed_trades": len(closed), "wins": sum(1 for c in closed if (c.get("pnl") or 0) > 0),
                  "open_trades": len(book.get("open", [])), "as_of": (last or {}).get("ts"),
                  "first_trade": min([c["opened"][:10] for c in closed] + [p["opened"][:10] for p in book.get("open", [])], default=None)}
        return {"profit": profit, "start_cash": start, "equity": round(equity, 2), "cash": round(cash, 2),
                "return_pct": round((equity / start - 1) * 100, 2), "spy_return_pct": spy_ret, "started": book.get("started"),
                "series": series, "holdings": holdings, "trades": trades, "rules": rules_view,
                "rules_approved": r.get("approved_by_owner"), "mode": r.get("mode"),
                "graduation": tr.graduation(book, equity, spy_ret, a), "library": ml.overview(),
                "account": a, "trader": TA.ACCOUNTS[a]["name"], "deposits": book.get("deposits", []),
                # Oct 22: what it's doing — standing orders, what it's watching, its latest decisions
                "orders": [{"ticker": o.get("ticker"), "side": o.get("side", "long"), "trigger": o.get("trigger"), "stop": o.get("stop"),
                            "target": o.get("target"), "size": o.get("size_usd"), "placed": (o.get("placed") or "")[:16],
                            "expires": o.get("expires"), "thesis": o.get("thesis", ""), "sources": _real_sources(o.get("sources"))}
                           for o in book.get("orders") or []],
                "watchlist": _json(TA.path("watch", a), []),
                "decisions": [{"when": r_.get("ts", "")[:16], "answer": _short(r_.get("answer", ""), 420)}
                              for r_ in reversed([x for x in _jsonl(LOGS / "specialists.jsonl")
                                                  if (x.get("key") or x.get("specialist")) in ("swing_trader", "Stockbroker") and x.get("answer")][-8:])],
                "trade_count": len(book.get("open", [])) + len(closed),
                "last_trade": max([c["opened"][:16] for c in closed] + [p["opened"][:16] for p in book.get("open", [])], default=None)}
    return await asyncio.to_thread(build)


def _real_sources(srcs):
    import re as _re
    return [x for x in (srcs or []) if isinstance(x, dict) and str(x.get("url", "")).startswith("http")
            and not _re.search(r"example\.(com|org|net)|placeholder", str(x.get("url", "")), _re.I)]


@router.get("/market/lessons")
async def market_lessons(acct: str = "swing"):
    """What a trader has learned and will use — grouped: news, hands-on trading, strategy study, __OWNER__'s library."""
    from shared import trading_accounts as TA
    a = acct if acct in TA.ACCOUNTS else "swing"
    import asyncio, re as _re

    def build():
        groups = {"news": [], "hands_on": [], "strategy": [], "library": []}
        pb = TA.path("playbook", a)
        lines = pb.read_text().splitlines() if pb.exists() else []
        for ln in lines:
            m = _re.match(r"- (\d{4}-\d{2}-\d{2}) \[([^\]]*)\] (.*)", ln)
            if not m:
                continue
            day, tag, text = m.groups()
            kind, _, topic = tag.partition("|") if "|" in tag else ("", "", tag)
            if kind not in groups:
                kind = "library" if _re.search(r"\.(pdf|epub|docx?|txt)\b", text, _re.I) else "strategy"
            src = _re.search(r"\(([^()]*https?://[^()]*)\)\s*$", text)
            url = _re.search(r"https?://\S+?(?=[,)\s]|$)", src.group(1)) if src else None
            label = _re.sub(r"\s*https?://[^,\s)]+,?", "", src.group(1)).strip(" ,") if src else ""
            body = text[:src.start()].strip() if src else text
            groups[kind].append({"day": day, "topic": topic, "text": body, "source": label, "url": url.group(0) if url else None})
        book = _json(TA.path("paper", a), {"closed": []})
        for c in book.get("closed", []):
            if not c.get("lesson"):
                continue
            pnl = c.get("pnl") or 0
            facts = (f"{'Bought' if c['side'] == 'long' else 'Shorted'} {c['ticker']} at {c['entry']} on {c['opened'][:10]}, "
                     f"closed at {c.get('exit')} on {str(c.get('closed'))[:10]} → {'+' if pnl >= 0 else '-'}${abs(pnl):,.2f}"
                     f" (target was {c.get('target')}, stop {c.get('stop')})")
            groups["hands_on"].append({"day": str(c.get("closed"))[:10], "topic": f"Practice trade: {c['ticker']}",
                                       "text": c["lesson"], "facts": facts, "source": "its own practice trade", "url": None})
        for k in groups:
            groups[k].sort(key=lambda r: r["day"], reverse=True)
        try:
            from shared import market_books
            books = [b for b in market_books.books() if a in market_books.for_trader(b["title"])]
        except Exception:
            books = []
        return {"groups": groups, "total": sum(len(v) for v in groups.values()), "books": books}
    return await asyncio.to_thread(build)


@router.get("/market/weekend")
async def market_weekend_view(acct: str = "swing"):
    """Weekend write-ups (review, backtests, game plan…) and money-rule suggestions waiting for __OWNER__."""
    import asyncio
    from shared import market_weekend as mw
    return {"notes": await asyncio.to_thread(mw.notes, 30, "swing"), "proposals": mw.pending()}


@router.post("/market/rules/proposal")
async def market_rule_proposal(body: dict):
    from shared import market_weekend as mw, decisions
    r = mw.decide(body.get("id", ""), bool(body.get("approve")))
    if r.get("ok"):
        decisions.record("market", "approved" if body.get("approve") else "skipped", "Money-rule suggestion: " + r["message"])
    return r


@router.post("/market/rules/approve")
async def market_rules_approve():
    from shared import trading_rules as tr
    from shared import decisions
    r = tr.rules()
    r["approved_by_owner"] = True
    r["suggested"] = []
    r["approved_at"] = time.strftime("%Y-%m-%d %H:%M")
    tr.save(r)
    decisions.record("market", "approved", "Market Analyst money rules (as shown on the dashboard)")
    return {"ok": True, "message": "Rules approved. They stay hard limits; tell Claude any time you want one changed."}


# ---- Fantasy Football: Yahoo connection, advice, sleep/wake ------------------------------------------

@router.get("/fantasy")
async def fantasy_overview():
    import asyncio
    from shared import yahoo_fantasy as yf, agent_state

    def build():
        recs = _jsonl(DATA / "fantasy" / "recommendations.jsonl")
        return {"status": yf.status(), "asleep": agent_state.asleep("fantasy_football"),
                "recommendations": list(reversed(recs[-10:])), "redirect": yf.REDIRECT}
    return await asyncio.to_thread(build)


@router.post("/fantasy/keys")
async def fantasy_keys(body: dict):
    from shared import yahoo_fantasy as yf
    if not body.get("client_id") and not body.get("client_secret"):
        yf.CFG.unlink(missing_ok=True)
        return {"ok": True, "message": "Cleared — paste your Client ID and Client Secret again."}
    try:
        r = yf.save_keys(body.get("client_id", ""), body.get("client_secret", ""))
    except yf.YahooError as e:
        return {"ok": False, "message": str(e)}
    return {**r, "message": "Keys saved. Now click “Sign in to Yahoo”."}


@router.post("/fantasy/signin")
async def fantasy_signin():
    import subprocess
    from shared import yahoo_fantasy as yf
    url = yf.signin_url()
    try:
        __import__("shared.kit", fromlist=["x"]).open_path(url)
    except Exception:
        pass
    return {"ok": True, "url": url}


@router.post("/fantasy/finish")
async def fantasy_finish(body: dict):
    import asyncio
    from shared import yahoo_fantasy as yf
    try:
        r = await asyncio.to_thread(yf.finish_signin, body.get("pasted", ""))
    except yf.YahooError as e:
        return {"ok": False, "message": str(e)}
    except Exception as e:
        return {"ok": False, "message": f"Something went wrong: {e}"[:300]}
    return {"ok": True, "message": f"Connected ✓ — {r.get('team')} in {r.get('league')} ({r.get('season')} season).", **r}


@router.post("/fantasy/web-login")
async def fantasy_web_login():
    """Opens Jarvis's browser window on this Mac so __OWNER__ can sign in to Yahoo once."""
    import asyncio, subprocess, sys
    from shared import yahoo_fantasy as yf
    _LINEUP_CACHE.clear()
    # Already signed in from an earlier window? Then just find the team — no window needed.
    r = await asyncio.to_thread(yf.run_web, "detect", timeout=90)
    if r.get("ok"):
        asyncio.create_task(asyncio.to_thread(yf.run_web, "scrape"))
        return {"ok": True, "message": f"Connected ✓ — {r.get('team_name')}. Reading your lineup now (about a minute)."}
    log = open(ROOT / "logs" / "yahoo_login.log", "a")
    # its own session, so restarting Jarvis can't close the window while you're signing in
    subprocess.Popen([sys.executable, "-m", "shared.yahoo_web", "login"], cwd=str(ROOT), stdout=log, stderr=log,
                     start_new_session=True)
    return {"ok": True, "message": "A browser window is opening on your Mac — sign in to Yahoo there. It closes by itself when it finds your team."}


@router.post("/fantasy/refresh")
async def fantasy_refresh():
    import asyncio
    from shared import yahoo_fantasy as yf
    r = await asyncio.to_thread(yf.run_web, "scrape")
    _LINEUP_CACHE.clear()
    return {"ok": r.get("ok"), "message": "Updated from Yahoo ✓" if r.get("ok") else r.get("message")}


@router.post("/fantasy/reconnect")
async def fantasy_reconnect():
    from shared import yahoo_fantasy as yf
    _LINEUP_CACHE.clear()
    r = yf.reconnect()
    return {**r, "message": "OK — now click “Sign in to Yahoo” and paste the new address."}


@router.post("/agents/{key}/sleep")
async def agent_sleep(key: str, body: dict):
    from shared import agent_state
    return agent_state.set_asleep(key, bool(body.get("asleep", True)))


@router.post("/documents/open-folder")
async def documents_open_folder():
    import subprocess
    from shared import doc_tools as dt
    dt.DOCS.mkdir(exist_ok=True)
    dt.SIG_IN.mkdir(parents=True, exist_ok=True)
    __import__("shared.kit", fromlist=["x"]).open_path(str(dt.DOCS))
    return {"ok": True}


_LINEUP_CACHE: dict = {}
SLOT_ORDER = ["QB", "RB", "WR", "TE", "W/R/T", "W/R", "W/T", "Q/W/R/T", "K", "DEF", "BN", "IR"]


@router.get("/fantasy/lineup")
async def fantasy_lineup(week: int = 0):
    """__OWNER__'s lineup and bench for a week, with headshots, projected and actual points, snap % and usage."""
    import asyncio
    key = week or 0
    hit = _LINEUP_CACHE.get(key)
    if hit and time.time() - hit[0] < 120:
        return hit[1]

    def build():
        from shared import yahoo_fantasy as yf, nfl_data as nd
        if not yf.status().get("connected"):
            return {"connected": False}
        info = _LINEUP_CACHE.get("info")
        if not info or time.time() - info[0] > 600:
            info = (time.time(), yf.league_info())
            _LINEUP_CACHE["info"] = info
        li = info[1]
        try:
            from shared import yahoo_web as _yw
            cur = int((_yw.cached_roster() or {}).get("week") or li.get("current_week") or 1)
        except Exception:
            cur = int(li.get("current_week") or 1)
        w = week or cur
        ppr = li.get("points_per_reception")
        try:
            ppr = float(ppr) if ppr is not None else 1.0
        except (TypeError, ValueError):
            ppr = 1.0
        scoring = "ppr" if ppr >= 1 else "half" if ppr >= 0.5 else "std"
        r = yf.roster(w)
        try:
            pts = yf.roster_points(w)
        except Exception:
            pts = {"week": {}, "season": {}}
        proj = nd.projections(w, scoring)
        try:
            m = yf.matchup(w) if w == cur else {}
        except Exception:
            m = {}
        if w != cur:
            from shared import yahoo_web as _yw2
            m = _yw2.parse_matchup(r.get("page_text") or "") if isinstance(r, dict) else {}
        players = []
        for p in r["players"]:
            nm, tm, pos = p.get("name") or "", p.get("team") or "", p.get("position") or ""
            pk = "def:" + tm if pos == "DEF" else nd.norm(nm)
            row = {"name": nm, "team": tm, "position": pos, "slot": p.get("slot") or "BN",
                   "headshot": p.get("headshot") or nd.headshot(nm, tm, pos),
                   "projected": p.get("projected") if p.get("projected") is not None else proj.get(pk),
                   "opponent": p.get("opponent") or proj.get("_opp:" + pk),
                   "game": p.get("game") or "",
                   "points": pts["week"].get(p.get("player_key")), "season_points": pts["season"].get(p.get("player_key")),
                   "status": p.get("yahoo_status") or "", "status_note": p.get("yahoo_status_note") or "",
                   "injury_note": p.get("injury_note") or "", "bye": p.get("bye_week")}
            if pos != "DEF" and pos != "K":
                try:
                    rep = nd.player_report(nm, tm, 3)
                    sn = [x["pct"] for x in rep.get("snap_pct_by_week", [])]
                    us = rep.get("usage_by_week", [])
                    row["snap_last"] = sn[-1] if sn else None
                    row["snap_avg"] = round(sum(sn) / len(sn)) if sn else None
                    row["snap_trend"] = rep.get("snap_trend")
                    if us:
                        row["targets_avg"] = round(sum((u.get("targets") or 0) for u in us) / len(us), 1)
                        row["carries_avg"] = round(sum((u.get("carries") or 0) for u in us) / len(us), 1)
                    inj = rep.get("injury") or {}
                    row["practice"] = inj.get("practice")
                    if inj.get("status") and inj.get("status") != "healthy" and not row["status"]:
                        row["status"] = inj["status"]
                except Exception:
                    pass
            players.append(row)
        order = {s: i for i, s in enumerate(SLOT_ORDER)}
        players.sort(key=lambda x: order.get(x["slot"], 50))
        starters = [x for x in players if x["slot"] not in ("BN", "IR")]
        return {"connected": True, "week": w, "current_week": cur, "scoring": {"ppr": "PPR", "half": "Half PPR", "std": "Standard"}[scoring],
                "team": r.get("team"), "league": li.get("league"),
                "me": m.get("me"), "opponent": m.get("opponent"),
                "starters_projected": round(sum(x["projected"] or 0 for x in starters), 1),
                "starters": starters, "bench": [x for x in players if x["slot"] == "BN"], "ir": [x for x in players if x["slot"] in ("IR", "IR+")],
                "updated": r.get("updated"), "stale_warning": r.get("stale_warning"),
                "record": li.get("record"), "rank": li.get("rank"),
                "note": "Points and projections: Yahoo (Sleeper fills in any missing projection) — display only; the agent decides on snaps, usage, matchups and injuries."}
    try:
        out = await asyncio.to_thread(build)
    except Exception as e:
        return {"connected": True, "error": f"{type(e).__name__}: {e}"[:300]}
    _LINEUP_CACHE[key] = (time.time(), out)
    return out


@router.get("/email/{email_id}")
async def email_full(email_id: str):
    """The full email behind a Coordinator card item (read-only; nothing is marked, moved or sent)."""
    import asyncio
    from shared import state_store

    def get():
        acc, _, mid = email_id.partition(":")
        if not mid:
            return {"error": "Unknown email."}
        g = state_store.get_gmail_account(acc)
        if g:
            from shared.clients import gmail
            m = gmail.get_message(acc, mid)
            inbox = g.email_address
        else:
            from shared.clients import mailbox
            m = mailbox.get_message(acc, mid)
            inbox = next((a.email_address for a in mailbox.list_accounts() if a.account_id == acc), acc)
        name, addr = _sender_parts(m.get("sender", ""))
        return {"from_name": name, "from_address": addr, "to_inbox": inbox, "subject": m.get("subject", ""), "date": m.get("date", ""),
                "body": (m.get("body") or m.get("snippet") or "")[:60000],
                "attachments": [a.get("name") or a.get("filename") for a in (m.get("attachments") or [])]}
    try:
        return await asyncio.to_thread(get)
    except Exception as e:
        return {"error": f"Couldn't open that email: {e}"[:300]}



# ---- Oct 24: __OWNER__'s own buttons on the Coordinator's emails: archive, hide, reply (draft / write his own, send) ----

def _email_parts(email_id: str):
    from shared import state_store
    acc, _, mid = (email_id or "").partition(":")
    if not mid:
        raise ValueError("Unknown email.")
    return ("gmail" if state_store.get_gmail_account(acc) else "imap"), acc, mid


def _email_hide(email_id: str) -> None:
    p = DATA / "email_hidden.json"
    h = _json(p, [])
    if email_id not in h:
        h.append(email_id)
    p.write_text(json.dumps(h[-2000:]))
    _RESP_CACHE.pop("agents", None)


def _email_log(entry: dict) -> None:
    with open(LOGS / "email_actions.jsonl", "a") as f:
        f.write(json.dumps({"ts": time.strftime("%Y-%m-%d %H:%M:%S"), **entry}) + "\n")


@router.post("/email/archive")
async def email_archive(body: dict):
    """Archive in his mail (Gmail: out of the Inbox, kept in All Mail; iCloud: moved to Archive) and off the card. Never deletes."""
    import asyncio

    def go():
        prov, acc, mid = _email_parts(body.get("id", ""))
        if prov == "gmail":
            from shared.clients import gmail
            m = gmail.get_message(acc, mid)
            gmail._service_for_account(acc).users().messages().modify(userId="me", id=mid, body={"removeLabelIds": ["INBOX"]}).execute()
        else:
            from shared.clients import mailbox
            m = mailbox.get_message(acc, mid)
            conn = mailbox._imap_connect(mailbox._get_account(acc))
            try:
                conn.select("INBOX")
                st, _ = conn.uid("MOVE", mid, "Archive")
                if st != "OK":
                    st, _ = conn.uid("COPY", mid, "Archive")
                    if st == "OK":
                        conn.uid("STORE", mid, "+FLAGS", "(\\Deleted)")
                        conn.expunge()
                if st != "OK":
                    raise RuntimeError("iCloud didn't accept the move to Archive")
            finally:
                conn.logout()
        _email_log({"account": acc, "action": "archive", "label": "__OWNER__ tapped Archive", "from": (m.get("sender") or "")[:80],
                    "subject": (m.get("subject") or "")[:120]})
        _email_hide(body.get("id", ""))
        return {"ok": True, "message": "Archived — it's out of your inbox and off the card (still in All Mail / Archive, nothing deleted)."}
    try:
        return await asyncio.to_thread(go)
    except Exception as e:
        return {"ok": False, "message": f"Couldn't archive it: {str(e)[:160]}"}


@router.post("/email/hide")
def email_hide(body: dict):
    _email_hide(body.get("id", ""))
    return {"ok": True, "message": "Removed from the card (it's still in your inbox)."}


@router.post("/email/draft")
async def email_draft(body: dict):
    """Jarvis writes a reply in __OWNER__'s voice (matched to the sender's tone) and saves it as a draft. Never sends."""
    import asyncio
    from shared import reply_queue as rq

    def go():
        prov, acc, mid = _email_parts(body.get("id", ""))
        thread = None
        if prov == "gmail":
            from shared.clients import gmail
            thread = gmail.get_message(acc, mid).get("thread_id")
        r = rq.write_reply("gmail" if prov == "gmail" else "imap", acc, mid, thread, body.get("note") or "", body.get("draft_id") or None)
        return {"ok": True, **r, "message": "Draft written and saved to your Drafts — nothing was sent. Edit it below, then Send or keep it as a draft."}
    try:
        return await asyncio.to_thread(go)
    except Exception as e:
        return {"ok": False, "message": f"Couldn't write the draft: {str(e)[:160]}"}


def _email_reply_target(prov: str, acc: str, mid: str) -> tuple[str, str, str | None]:
    from shared import email_triage as et
    if prov == "gmail":
        from shared.clients import gmail
        m = gmail.get_message(acc, mid)
    else:
        from shared.clients import mailbox
        m = mailbox.get_message(acc, mid)
    to = et._addr(m.get("sender", "")) or m.get("sender", "")
    subj = m.get("subject", "") or ""
    return to, (subj if subj.lower().startswith("re:") else f"Re: {subj}"), m.get("thread_id")


def _email_save(prov: str, acc: str, to: str, subject: str, text: str, thread: str | None, draft_id: str | None) -> str | None:
    if prov == "gmail":
        from shared.clients import gmail
        d = gmail.update_draft(acc, draft_id, to, subject, text, thread) if draft_id else gmail.create_draft(acc, to, subject, text, thread)
        return d["draft_id"]
    from shared.clients import mailbox
    if draft_id:
        try:
            mailbox.delete_draft(acc, draft_id)
        except Exception:
            pass
    return mailbox.create_draft(acc, to, subject, text).get("draft_uid")


@router.post("/email/save-draft")
async def email_save_draft(body: dict):
    import asyncio

    def go():
        prov, acc, mid = _email_parts(body.get("id", ""))
        to, subject, thread = _email_reply_target(prov, acc, mid)
        did = _email_save(prov, acc, to, subject, (body.get("text") or "").strip(), thread, body.get("draft_id") or None)
        return {"ok": True, "draft_id": did, "message": "Saved to your Drafts — nothing was sent."}
    try:
        return await asyncio.to_thread(go)
    except Exception as e:
        return {"ok": False, "message": f"Couldn't save the draft: {str(e)[:160]}"}


@router.post("/email/send")
async def email_send(body: dict):
    """__OWNER__ tapped Send and confirmed: the reply goes out through the normal approval path (shared/actions.py)."""
    import asyncio

    def go():
        from shared import actions, state_store
        from shared.models import PendingApproval
        text = (body.get("text") or "").strip()
        if len(text) < 2:
            return {"ok": False, "message": "Write the reply first."}
        prov, acc, mid = _email_parts(body.get("id", ""))
        to, subject, thread = _email_reply_target(prov, acc, mid)
        did = _email_save(prov, acc, to, subject, text, thread, body.get("draft_id") or None)
        if prov == "gmail":
            appr = PendingApproval(kind="gmail_send", summary=f"Reply to {to}: {subject} (__OWNER__ tapped Send)",
                                   payload={"account": acc, "draft_id": did})
        else:
            appr = PendingApproval(kind="mailbox_send", summary=f"Reply to {to}: {subject} (__OWNER__ tapped Send)",
                                   payload={"account": acc, "to": to, "subject": subject, "body": text, "draft_uid": did})
        state_store.create_pending_approval(appr)
        actions.execute_approval(appr)                       # approved by __OWNER__'s Send + confirm in the dashboard
        _email_log({"account": acc, "action": "sent reply", "label": "__OWNER__ tapped Send", "from": to[:80], "subject": subject[:120]})
        _email_hide(body.get("id", ""))
        return {"ok": True, "message": f"Sent to {to}."}
    try:
        return await asyncio.to_thread(go)
    except Exception as e:
        return {"ok": False, "message": f"Couldn't send it: {str(e)[:160]} — it's saved in your Drafts."}


# ---- Phone access (Tailscale) ---------------------------------------------------------------------

def _tailscale_bin() -> str | None:
    import shutil
    # the real command-line tool first: the app's own binary can't be used from a background service
    # ("The Tailscale GUI failed to start")
    for c in ("/usr/local/bin/tailscale", "/opt/homebrew/bin/tailscale", shutil.which("tailscale") or "",
              "/Applications/Tailscale.app/Contents/MacOS/Tailscale"):
        if c and Path(c).exists():
            return c
    return None


@router.get("/phone/status")
async def phone_status():
    import asyncio, json as _j, re, subprocess

    def build():
        ts = _tailscale_bin()
        out = {"tailscale_installed": bool(ts) or Path("/Applications/Tailscale.app").exists(),
               "dashboard_built": (ROOT / "ui" / "dist" / "index.html").exists(),
               "cli_missing": not ts or ts.startswith("/Applications/")}
        if not ts:
            return out
        try:
            st = _j.loads(subprocess.run([ts, "status", "--json"], capture_output=True, text=True, timeout=15).stdout or "{}")
        except Exception:
            st = {}
        me = st.get("Self") or {}
        out["signed_in"] = st.get("BackendState") == "Running"
        out["state"] = st.get("BackendState")
        dns = (me.get("DNSName") or "").rstrip(".")
        out["computer_name"] = me.get("HostName")
        out["other_devices"] = [{"name": p.get("HostName"), "os": p.get("OS"), "online": p.get("Online")}
                                for p in (st.get("Peer") or {}).values()]
        if dns:
            out["phone_url"] = f"https://{dns}/app/"
        try:
            serve = subprocess.run([ts, "serve", "status"], capture_output=True, text=True, timeout=15).stdout
        except Exception:
            serve = ""
        out["sharing_on"] = "8765" in serve
        log = ROOT / "logs" / "tailscale.log"
        if log.exists():
            links = re.findall(r"https://login\.tailscale\.com/\S+", log.read_text(errors="ignore")[-4000:])
            if links and not out["sharing_on"]:
                out["enable_link"] = links[-1]
        return out
    return await asyncio.to_thread(build)


@router.post("/phone/share")
async def phone_share():
    """Turn on private sharing to __OWNER__'s own devices (tailscale serve → this bridge)."""
    import subprocess
    ts = _tailscale_bin()
    if not ts:
        return {"ok": False, "message": "Tailscale isn't installed on this Mac yet."}
    with open(ROOT / "logs" / "tailscale.log", "a") as f:
        subprocess.Popen([ts, "serve", "--bg", "8765"], stdout=f, stderr=f)
    return {"ok": True, "message": "Turning it on… check again in a few seconds."}

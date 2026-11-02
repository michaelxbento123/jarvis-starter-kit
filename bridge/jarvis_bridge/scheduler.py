"""Publishes queued social posts once their scheduled time arrives.

Native platform-side scheduling varies (Facebook supports it, Instagram and
TikTok's posting APIs generally don't for third-party apps), so rather than
depend on inconsistent per-platform support, the bridge owns scheduling
uniformly: poll social_queue for due posts, publish, log the result. This
is what makes "Jarvis queues posts and reports what went out" (build-spec
Section 5) true regardless of platform.
"""
from __future__ import annotations

import asyncio
import json
import logging
import sys
import time
from pathlib import Path

from shared import actions, state_store
from bridge.jarvis_bridge import ws

logger = logging.getLogger("jarvis_bridge.scheduler")

POLL_INTERVAL_SECONDS = 30


_HEART = Path(__file__).resolve().parents[2] / "data" / "heartbeat.json"


def _heartbeat() -> None:
    """Notices when the Mac was asleep (or Jarvis was off): a gap of 20+ minutes between ticks is logged
    to data/sleep_log.jsonl so the health check can explain late or missed jobs."""
    import json as _j
    now = time.time()
    try:
        last = _j.loads(_HEART.read_text()).get("last", now)
    except Exception:
        last = now
    if now - last > 1200:
        with open(_HEART.parent / "sleep_log.jsonl", "a") as f:
            f.write(_j.dumps({"from": time.strftime("%Y-%m-%d %H:%M", time.localtime(last)),
                              "to": time.strftime("%Y-%m-%d %H:%M", time.localtime(now)),
                              "minutes": int((now - last) / 60)}) + "\n")
    _HEART.parent.mkdir(exist_ok=True)
    _HEART.write_text(_j.dumps({"last": now}))


_STEP_TIMEOUT = {"posting": 240, "default": 300}


def _on(agent: str, feature: str | None = None) -> bool:
    """Starter Kit: is this agent (and feature) turned on in setup? (kit/settings.json; read fresh every time)"""
    try:
        from shared import kit
        return kit.on(agent, feature)
    except Exception:
        return True


# which agent/feature each loop step belongs to (steps for agents or features turned off are skipped)
_STEP_OWNER = {
    "social queue": ("social_media_manager", "auto_posting"),
    "briefing": ("jarvis", "morning_briefing"),
    "reply queue": ("executive_assistant", "reply_drafts"),
    "ads daily": ("ads_strategist", "daily_stats"),
    "video stats": ("social_media_manager", "video_stats"),
    "calendar": ("executive_assistant", "calendar"),
    "ads recommendations": ("ads_strategist", "recommendations"),
    "real estate": ("real_estate_analyst", "lead_checks"),
    "paper snapshot": ("swing_trader", None),
    "content growth": ("social_media_manager", "growth_report"),
    "game tickets": ("executive_assistant", "game_tickets"),
    "job hunt": ("career_agent", "job_search"),
    "job fit checks": ("career_agent", "fit_checks"),
    "resume + cover letter PDFs": ("career_agent", None),
    "post due videos": ("social_media_manager", "auto_posting"),
    "confirm live videos": ("social_media_manager", "auto_posting"),
}


async def _guard(name: str, coro, timeout: float) -> None:
    own = _STEP_OWNER.get(name)
    if own and not _on(*own):
        if hasattr(coro, "close"):
            coro.close()                 # never started — avoids "coroutine was never awaited" warnings
        return
    """One step of the loop. If it hangs (e.g. a network call that never returns after the Mac wakes from
    sleep), give up on it after `timeout` seconds so everything else keeps running."""
    try:
        await asyncio.wait_for(coro, timeout)
    except asyncio.TimeoutError:
        logger.error("scheduler step '%s' took over %ss — skipped this round", name, int(timeout))
    except Exception:
        logger.exception("scheduler step '%s' failed", name)


async def _posting_forever() -> None:
    """Video posting has its own loop (every 30s) so nothing else can ever hold it up — Oct 17: a hung
    network call after the Mac woke from sleep froze the shared loop and the 9am video was missed."""
    while True:
        try:
            _heartbeat()
        except Exception:
            logger.exception("heartbeat failed")
        await _guard("post due videos", _post_due_videos(), _STEP_TIMEOUT["posting"])
        await _guard("confirm live videos", _confirm_live_videos(), 120)
        await asyncio.sleep(POLL_INTERVAL_SECONDS)


_IM_STATE = Path(__file__).resolve().parent.parent.parent / "data" / "imessage_state.json"


async def _imessage_forever() -> None:
    """Texts from __OWNER__'s iPhone to Jarvis's Apple ID: answered like a typed request, reply sent back by iMessage.
    Only __OWNER__'s own number/email are answered (shared/imessage.allowed); everyone else is ignored."""
    import json as _j
    from shared import imessage
    from bridge.jarvis_bridge import voice_turn
    last = None
    try:
        last = int(_j.loads(_IM_STATE.read_text()).get("last"))
    except Exception:
        pass
    while True:
        if not (_on("executive_assistant", "imessage") and sys.platform == "darwin"):   # Mac-only feature, off by default
            await asyncio.sleep(60)
            continue
        try:
            ok, _why = await asyncio.to_thread(imessage.can_read)
            if ok and imessage.allowed():
                if last is None:
                    last = await asyncio.to_thread(imessage.latest_rowid)   # never answer texts from before setup
                msgs = await asyncio.to_thread(imessage.new_messages, last)
                for m in msgs:
                    last = max(last, m["rowid"])
                    _IM_STATE.write_text(_j.dumps({"last": last}))
                    if imessage.norm(m["from"]) not in imessage.allowed() or time.time() - m["at"] > 3600:
                        continue
                    imessage._log({"dir": "in", "from": m["from"], "text": m["text"][:500]})
                    if not m["text"]:
                        await asyncio.to_thread(imessage.send, m["from"], "I can only read text messages for now — type it out and I'll handle it.")
                        continue
                    turn = asyncio.create_task(voice_turn.run_turn(
                        "[__OWNER__ texted this from his iPhone — reply in a short text message, plain text, no markdown] "
                        + m["text"], speak=False))
                    done, _ = await asyncio.wait({turn}, timeout=20)
                    if not done:
                        await asyncio.to_thread(imessage.send, m["from"], "On it — give me a minute.")
                    try:
                        reply = await asyncio.wait_for(turn, timeout=900)
                    except Exception:
                        reply = "Sorry — that one didn't finish. Try asking again."
                    reply = voice_turn._strip_markdown(reply or "") or "Done."
                    for i in range(0, min(len(reply), 6000), 1800):
                        await asyncio.to_thread(imessage.send, m["from"], reply[i:i + 1800])
        except Exception:
            logger.exception("iMessage loop error")
        await asyncio.sleep(3)


async def _market_watch_forever() -> None:
    """Every minute the stock market is open: fill the swing trader's standing orders whose trigger was crossed; every
    5 minutes: check stops/targets on open trades. Code only — no AI, so it costs nothing."""
    last_settle = 0.0
    while True:
        try:
            from shared import trading_rules as tr, agenda as _ag
            if _on("swing_trader", "price_watch") and tr.market_open() and not _ag.is_skipped("market_day"):
                def work(do_settle):
                    from bridge.jarvis_bridge.routes_agents import _load_specialists
                    _load_specialists()
                    import sys
                    from shared import trading_accounts as TA
                    tt = sys.modules["jarvis_plugin.tools_trading"]
                    with TA.use("swing"):
                        out = tt.fill_orders()
                        if do_settle:
                            out += tt.settle_now()
                    return out
                do_settle = time.time() - last_settle > 300
                notes = await asyncio.wait_for(asyncio.to_thread(work, do_settle), 50)
                if do_settle:
                    last_settle = time.time()
                for n_ in notes:
                    logger.info("market watch: %s", n_)
                    try:
                        from shared import decisions
                        decisions.record("market", "approved", "Swing trader (practice money): " + n_)
                    except Exception:
                        pass
        except Exception:
            logger.exception("market watch tick failed")
        await asyncio.sleep(60)


async def run_forever() -> None:
    asyncio.create_task(_posting_forever())
    asyncio.create_task(_market_watch_forever())
    asyncio.create_task(_imessage_forever())
    try:
        from shared import voicemail as _vm
        if _vm.configured():
            from bridge.jarvis_bridge.routes_comms import start_public_line
            asyncio.create_task(asyncio.to_thread(start_public_line))
    except Exception:
        logger.exception("couldn't start the voicemail line")
    while True:
        try:
            _LOOP_BEAT["last"] = time.time()
            (_HEART.parent / "loop_beat.json").write_text('{"last": %f}' % time.time())
        except Exception:
            pass
        from bridge.jarvis_bridge.routes_agents import present_briefing_if_due
        steps = [
            ("social queue", _publish_due_posts, 120),
            ("briefing", present_briefing_if_due, 120),
            ("reply queue", _refresh_reply_queue, 300),
            ("ads daily", _refresh_ads_daily, 300),
            ("video stats", _refresh_video_stats, 180),
            ("calendar", _calendar_tick, 180),
            ("ads recommendations", _refresh_ads_recommendations, 300),
            ("real estate", _real_estate_tick, 600),
            ("paper snapshot", _paper_snapshot, 180),
            ("content growth", _growth_tick, 600),
            ("game tickets", _tickets_tick, 400),
            ("job hunt", _jobs_tick, 30),
            ("job fit checks", _jobfit_tick, 150),
            ("resume + cover letter PDFs", _resume_pdf_tick, 150),
            ("fantasy + documents", _new_agents_tick, 60),
        ]
        for name, fn, timeout in steps:
            await _guard(name, fn(), timeout)
        if _on("documentor", "daily_journal"):
            await _guard("daily journal", asyncio.to_thread(_maybe_write_journal), 300)
        await asyncio.sleep(POLL_INTERVAL_SECONDS)


_LOOP_BEAT = {"last": time.time()}


_journal_written: set[str] = set()
_growth_done: set[str] = set()
_ff_done: set[str] = set()
_ff_running = False

FF_JOBS = {   # weekday (Mon=0) -> (hour, minute, kind, request)
    1: (19, 0, "waivers", "Tuesday waiver check: look at my roster (ff_my_team) and the available players at every position "
        "(ff_free_agents) and recommend only pickups who could START for me in the next few weeks, who to drop, and whether "
        "to spend waiver priority/FAAB. Base it on snap counts, usage, role and injuries, not projections."),
    3: (16, 0, "lineup", "Thursday lineup check (before Thursday Night Football): go through my whole lineup with ff_my_team "
        "and ff_matchup — start/sit for every slot, flagging anyone playing tonight, injuries and practice reports from the "
        "last 24 hours (web_search), and bye weeks. Snap counts, reliability, matchups and injuries — ignore projections."),
    2: (12, 0, "free_agents", "Wednesday free-agent check (claims have processed): any free agent who could START for me or is "
        "worth stashing as a big player later in the season — add BEFORE their game kicks off. Use news and rest-of-season "
        "outlook, not just this week, and say who to drop."),
    6: (11, 35, "final_check", "Sunday 11:35am final check before the 1pm games (inactives are out ~90 minutes before kickoff): latest injury reports and inactives, weather for "
        "outdoor games, and any last-minute lineup changes I should make (ff_my_team, web_search for news from this morning). "
        "If nothing changes, say the lineup is set."),
}


_ff_refresh = {"last": 0.0, "running": False}


def _ff_game_window() -> bool:
    n = time.localtime()
    return (n.tm_wday == 3 and n.tm_hour >= 19) or (n.tm_wday == 6 and n.tm_hour >= 12) or (n.tm_wday == 0 and n.tm_hour >= 19)


async def _ff_refresh_tick() -> None:
    """Keeps the Fantasy Football lineup current by reading Yahoo in Jarvis's browser: every 30 minutes during
    games (Thu night, Sun, Mon night), every 3 hours otherwise (7am-midnight). Runs in the background."""
    if _ff_refresh["running"] or not _ff_in_season() or time.localtime().tm_hour < 7:
        return
    every = 1800 if _ff_game_window() else 3 * 3600
    if time.time() - _ff_refresh["last"] < every:
        return
    from shared import agent_state, yahoo_web
    if agent_state.asleep("fantasy_football") or not yahoo_web.logged_in() or yahoo_web.state().get("needs_login"):
        return
    _ff_refresh.update(last=time.time(), running=True)

    async def go():
        try:
            from shared import yahoo_fantasy
            r = await asyncio.to_thread(yahoo_fantasy.run_web, "scrape")
            if r.get("needs_login"):
                await ws.broadcast_response_final("Fantasy Football: Yahoo signed Jarvis out — open the Fantasy Football card and click “Sign in to Yahoo” to reconnect.")
        except Exception:
            logger.exception("fantasy refresh failed")
        finally:
            _ff_refresh["running"] = False
    asyncio.create_task(go())


def _ff_in_season() -> bool:
    md = time.strftime("%m-%d")
    return md >= "09-01" or md <= "01-10"


async def _new_agents_tick() -> None:
    if _on("fantasy_football", "live_scores"):
        await _ff_refresh_tick()
    if _on("fantasy_football", "weekly_checks"):
        await _ff_jobs_tick()
    if _on("swing_trader", "trading_sessions"):
        await _market_trade_tick()
    if _on("jarvis", "nightly_backup"):
        await _backup_tick()
    if _on("jarvis", "team_calendar"):
        await _agenda_tick()
    elif _on("executive_assistant", "calendar"):
        await _calendar_queue()
    if _on("swing_trader", "book_study"):
        await _books_tick()


_books_running = False


async def _books_tick() -> None:
    """Market Analyst reads __OWNER__'s books (market_library) cover to cover in the background, resuming where it stopped."""
    global _books_running
    if _books_running:
        return
    from shared import market_books
    try:
        await asyncio.to_thread(market_books.sync)
        if not market_books.pending():
            return
    except Exception:
        logger.exception("book sync failed")
        return
    _books_running = True

    async def go():
        global _books_running
        try:
            r = await asyncio.to_thread(market_books.run_pending, 1500)
            logger.info("book reading: %s", r)
        except Exception:
            logger.exception("book reading failed")
        finally:
            _books_running = False
    asyncio.create_task(go())


_agenda_running = False


async def _calendar_queue() -> None:
    """Apple Calendar events __OWNER__ asked for that were queued while they couldn't be added directly
    (data/calendar_add_queue.json). Added for real with calendar_book.add — no AI involved — then reported."""
    q = _HEART.parent / "calendar_add_queue.json"
    if not q.exists():
        return
    try:
        items = json.loads(q.read_text())
    except Exception:
        return
    from shared import calendar_book
    left, done = [], []
    for ev in items:
        try:
            r = await asyncio.to_thread(calendar_book.add, ev["title"], ev["start"], ev.get("end"), bool(ev.get("all_day")),
                                        "", ev.get("notes", ""), False, ev.get("alert_minutes"))
            done.append(f"{r['title']} — {r['when']} ({r['calendar']})")
        except Exception as e:
            ev["error"] = str(e)[:200]
            left.append(ev)
    if left:
        q.write_text(json.dumps(left, indent=1))
    else:
        q.unlink()
    if done:
        try:
            from bridge.jarvis_bridge import ws
            await ws.broadcast_response_final("Added to your Apple Calendar, sir: " + "; ".join(done) + ".")
        except Exception:
            pass


async def _agenda_tick() -> None:
    await _calendar_queue()
    """Tasks __OWNER__ put on the team calendar: when one comes due, hand it to that agent (one at a time, in the
    background) and save the result on the calendar. "Me" tasks become reminders in Needs you."""
    global _agenda_running
    from shared import agenda
    due = await asyncio.to_thread(agenda.due_tasks)
    for t in due:
        if t["agent"] == "me":
            agenda.mark_reminder_shown(t["id"])
    due = [t for t in due if t["agent"] != "me"]
    if not due or _agenda_running:
        return
    t = due[0]
    _agenda_running = True
    req = ("SCHEDULED TASK from __OWNER__'s team calendar — do it now, following all of __OWNER__'s usual rules, then reply with "
           "a short report of what you did and found: " + t["title"])

    async def go():
        global _agenda_running
        ok, result = False, ""
        try:
            if t["agent"] == "jarvis":
                from bridge.jarvis_bridge import voice_turn
                result = await asyncio.wait_for(voice_turn.run_turn(req, speak=False), 900)
                ok = bool(result)
            else:
                def run():
                    from bridge.jarvis_bridge.routes_agents import _load_specialists
                    _load_specialists()
                    import sys
                    return sys.modules["jarvis_plugin.specialists"].run_specialist(t["agent"], req, deadline_s=600)
                r = await asyncio.to_thread(run)
                result = (r or {}).get("answer") or (r or {}).get("error") or ""
                ok = bool((r or {}).get("answer"))
        except Exception as e:
            result = f"Didn't finish: {type(e).__name__}"
            logger.exception("calendar task failed")
        finally:
            await asyncio.to_thread(agenda.record_run, t["id"], ok, result)
            _agenda_running = False
    asyncio.create_task(go())


_backup_done: set[str] = set()


async def _backup_tick() -> None:
    """Nightly save point of the Jarvis code at 3:15am (copied to GitHub when connected)."""
    n = time.localtime()
    day = time.strftime("%Y-%m-%d")
    if day in _backup_done or (n.tm_hour, n.tm_min) < (3, 15) or n.tm_hour > 5:
        return
    _backup_done.add(day)
    from shared import agenda as _ag
    if _ag.is_skipped("backup"):
        logger.info("nightly save point skipped today (__OWNER__)")
        return
    from shared import backup
    try:
        r = await asyncio.to_thread(backup.save_point, "nightly")
        logger.info("save point: %s", r)
    except Exception:
        logger.exception("nightly save point failed")


_mt_done: set[str] = set()
_mt_running = False
# __OWNER__, Oct 21: trade throughout regular hours to learn as much as possible — a session every hour (9:30am-4pm ET).
# Oct 22 (__OWNER__: trade from the open to the close): AI session every 30 minutes, plus a price watcher every minute
# (_market_watch_forever) that fills standing orders and checks stops/targets in between.
MARKET_SESSIONS = [(9, 40, "open")] + [(h, m, "stocks") for h in range(10, 16) for m in (0, 30) if (h, m) <= (15, 30)] + [(15, 45, "close")]
CRYPTO_SESSION = (12, 0, "crypto")                           # Saturdays and Sundays


LONG_SESSIONS: list = []   # Long-Term Investor removed (__OWNER__, Oct 22) — swing trader only


async def _market_trade_tick() -> None:
    """Practice-money sessions for BOTH traders (Oct 22). Stockbroker: every hour while the market is open
    (9:45am-3:40pm ET, skipping holidays; on 1pm early-close days 12:40 is the last) and crypto at noon on weekends.
    Long-Term Investor: 10:15am and 3:15pm on market days. Plus the weekend learning program (shared/market_weekend.py).
    Paper money only — real orders don't exist in the code."""
    global _mt_running
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from shared import trading_rules as tr, market_weekend as _mw, agenda as _ag
    n = datetime.now(ZoneInfo("America/New_York"))
    if n.weekday() < 5:
        sessions = ([(h, m, k, "swing_trader") for h, m, k in MARKET_SESSIONS] + [(h, m, k, "market_analyst") for h, m, k in LONG_SESSIONS]
                    + [(h, m, k, "swing_trader") for h, m, k, _t in _mw.WEEKDAY_OFFHOURS])
    else:
        sessions = [(*CRYPTO_SESSION, "swing_trader")] + [(h, m, k, ag) for wd, h, m, k, _t, ag in _mw.SESSIONS if wd == n.weekday()]
    early = n.strftime("%Y-%m-%d") in tr.NYSE_EARLY_CLOSE
    if not _mt_done:   # remember finished sessions across restarts
        try:
            _mt_done.update(json.loads((_HEART.parent / "market_sessions_done.json").read_text()))
        except Exception:
            pass
    for h, m, kind, agent in sorted(sessions):
        tag = n.strftime("%Y-%m-%d") + f"{h}{m}" + ("" if agent == "swing_trader" and kind in ("open", "stocks", "close", "crypto") else agent)
        mins_late = (n.hour * 60 + n.minute) - (h * 60 + m)
        if tag in _mt_done or _mt_running or mins_late < 0 or mins_late > 45:
            continue
        weekend_work = kind in _mw.PROMPTS
        if kind != "crypto" and not weekend_work and not tr.market_open(n):
            _mt_done.add(tag)
            continue
        if early and h >= 13 and kind.startswith("long"):
            _mt_done.add(tag)
            continue
        rid = ("market_crypto" if kind == "crypto" else f"wk_{kind}_{agent}" if weekend_work
               else f"long_{h:02d}{m:02d}" if kind.startswith("long") else f"market_{h:02d}{m:02d}")
        _mt_done.add(tag)
        if _ag.is_skipped(rid) or (kind != "crypto" and not weekend_work and _ag.is_skipped("market_day")):
            continue
        if early and (h, m) >= (13, 0) and kind in ("stocks", "close"):
            continue            # 1pm early close: no sessions after it
        if early and (h, m) == (12, 30) and agent == "swing_trader":
            kind = "close"      # 1pm close today: this is the last session
        _mt_running = True
        if weekend_work:
            req = _mw.prompt(kind)
        elif kind.startswith("long"):
            req = ("LONG-TERM INVESTING SESSION (" + n.strftime("%a %I:%M %p ET") + "). You hold companies for months to years. "
                   "1) Read your playbook (your books' principles) and trading_rules. 2) paper_portfolio: check every holding — "
                   "is the thesis still intact (real news, fundamentals)? Sell only if it broke or the price is far past fair "
                   "value. 3) Look for 0-2 excellent businesses (or broad ETFs) in a buy zone right now: market_fundamentals, "
                   "market_history, real news you read. 4) Buy with paper_open (horizon=long, side=long, a wide stop or "
                   "thesis-break level, sources = REAL articles you read this session), sized so the account stays "
                   "diversified; with a small account, fractional shares are fine. No trade is fine when nothing is a buy — say "
                   "exactly why. Save 1-2 lessons with market_playbook_save. Reply with what you bought/sold/held and why.")
        else:
            phase = {"open": ("OPENING SESSION: the market just opened — read the overnight news and pre-market movers, "
                              "write a short plan for the day (what you're watching and why), then trade the best setups. "),
                     "close": ("CLOSING SESSION (last one today): close every DAY trade (horizon=day) now with paper_close and the reason; "
                               "decide which swing trades to hold overnight and why; then a 3-line recap of today. "),
                     }.get(kind, "")
            req = ("GROWTH/SWING TRADING SESSION (" + n.strftime("%a %I:%M %p ET") + "). " + phase +
                   "GOAL: make as much as possible, compounding — take every setup that truly passes the rules. Volatility is "
                   "not a reason to sit out. SIZE EVERY TRADE BY RISK: about 1% of the account lost if the stop is hit (up to 2% "
                   "for your best setups); size_usd = that dollar risk ÷ the stop distance in %, capped by the rules and your "
                   "cash. 1) Read your playbook (your books' principles) and trading_rules. 2) paper_portfolio: manage every open "
                   "position — sell any whose setup failed (paper_close), let winners run. 3) market_snapshot and market_news, "
                   "check the market's trend, then scan your watchlist and today's leaders"
                   + (" — crypto only, the stock market is closed" if kind == "crypto" else "")
                   + " with market_technicals for breakouts from sound bases on strong volume. 4) For every setup that passes the "
                   "money rules (reward-to-risk 1.5+, stop set), OPEN IT NOW with paper_open: ticker, side, size_usd, stop, "
                   "target, horizon, strategy, thesis, and sources = REAL articles you read this session. This is practice money; "
                   "no permission needed. If none qualify, say exactly why. Only use paper_close to EXIT. Save 1-2 hands-on "
                   "lessons with market_playbook_save (kind=hands_on). Reply with the trades opened/closed and why.")

        def run(req=req, agent=agent):
            from bridge.jarvis_bridge.routes_agents import _load_specialists
            _load_specialists()
            import sys
            return sys.modules["jarvis_plugin.specialists"].run_specialist(agent, req, deadline_s=600)

        async def go(tag=tag):
            global _mt_running
            try:
                await asyncio.to_thread(run)
                try:   # remembered only once it FINISHED, so a restart mid-session runs it again instead of losing it
                    f = _HEART.parent / "market_sessions_done.json"
                    old = set(json.loads(f.read_text())) if f.exists() else set()
                    f.write_text(json.dumps(sorted(old | {tag})[-80:]))
                except Exception:
                    pass
            except Exception:
                logger.exception("market trading session failed")
            finally:
                _mt_running = False
        asyncio.create_task(go())
        return


async def _ff_jobs_tick() -> None:
    """Fantasy Football's scheduled checks (Tue 7pm waivers, Thu 4pm lineup, Sun 11am final check) — only in
    season, only when the agent is awake and Yahoo is connected. Runs in the background so posting etc. isn't held up."""
    global _ff_running
    n = time.localtime()
    job = FF_JOBS.get(n.tm_wday)
    if not job or _ff_running or not _ff_in_season():
        return
    h, m, kind, req = job
    tag = time.strftime("%Y-%m-%d") + kind
    if (n.tm_hour, n.tm_min) < (h, m) or n.tm_hour > h + 2 or tag in _ff_done:
        return
    from shared import agent_state, yahoo_fantasy
    if agent_state.asleep("fantasy_football") or not yahoo_fantasy.status().get("connected"):
        _ff_done.add(tag)
        return
    _ff_done.add(tag)
    from shared import agenda as _ag
    if _ag.is_skipped("ff"):
        return
    _ff_running = True

    def run():
        from bridge.jarvis_bridge.routes_agents import _load_specialists
        _load_specialists()
        import sys
        S = sys.modules["jarvis_plugin.specialists"]
        return S.run_specialist("fantasy_football", req + " Finish by saving it with ff_save_recommendation (kind=" + kind + ").",
                                deadline_s=420)

    async def go():
        global _ff_running
        try:
            r = await asyncio.to_thread(run)
            label = {"waivers": "waiver pickups", "free_agents": "free-agent check", "lineup": "lineup check", "final_check": "Sunday final check"}[kind]
            await ws.broadcast_response_final(f"Fantasy Football: your {label} is ready on the Fantasy Football card."
                                              if r and r.get("answer") else f"Fantasy Football: the {label} didn't finish — ask me to run it.")
        except Exception:
            logger.exception("fantasy football job failed")
        finally:
            _ff_running = False
    asyncio.create_task(go())


_jobs_done: set[str] = set()


async def _jobfit_tick() -> None:
    """Oct 24: every job that's ready to submit (or rated) gets the detailed fit check — rating, 'meets X of Y key
    requirements', what he has and what's missing — one job per pass, so the card always shows how well he fits.
    Older checks (before the Oct 24 v2 resume reading) are redone the same way, one per pass."""
    from shared import job_hunt as _jhf, job_fit as _jf
    todo = [j for j in _jhf.leads().values()
            if j.get("status") in ("ready", "reviewed") and (j.get("fitcheck") or {}).get("v", 1) < _jf.CHECK_VERSION and len(j.get("description") or "") >= 80
            and time.time() - (j.get("fitcheck_failed_at") or 0) > 3600]      # a failed check is retried after an hour
    if not todo:
        return
    j = sorted(todo, key=lambda x: (x.get("status") != "ready", x.get("found", "")))[0]
    r = await asyncio.to_thread(_jf.attach, j["id"])
    if not r.get("ok"):
        d = _jhf.leads()
        if j["id"] in d:
            d[j["id"]].update(fitcheck_failed=(r.get("message") or "")[:200], fitcheck_failed_at=time.time())
            _jhf._save_leads(d)


async def _resume_pdf_tick() -> None:
    """Oct 24: every prepared job's resume AND cover letter get PDFs made by Word (LibreOffice scrambles his resume),
    one at a time — tailoring and letters only save the Word files now, so Word is never flooded. A PDF is (re)made
    when it's missing or older than its Word file, written over the old one (no more "Resume 2.pdf"). When a job's
    __OWNER__ previews them in Jarvis; his Download button moves them into Downloads → "Resume/CoverLetters" (one copy).
    Works for up to ~100 seconds per pass; a failed file is retried after 10 minutes."""
    import os
    import shutil
    from pathlib import Path as _P
    from shared import job_hunt as _jhp, doc_tools as _dtp
    t0 = time.time()
    for jid, j in list(_jhp.leads().items()):
        if j.get("status") in ("skipped",):
            continue
        for key, wkey in (("resume", "resume_docx"), ("cover_letter", "cover_letter_docx")):
            if time.time() - t0 > 100:
                return
            j = _jhp.leads().get(jid) or {}
            w = j.get(wkey) or (j.get(key) if str(j.get(key, "")).endswith(".docx") else None)
            if not w or not _P(w).exists():
                continue
            pdf = _P(w).with_suffix(".pdf")
            cur = _P(str(j.get(key) or ""))                 # the PDF may already live in Resume/CoverLetters
            if cur.suffix.lower() == ".pdf" and cur.exists() and cur.stat().st_mtime >= _P(w).stat().st_mtime - 1:
                continue
            if pdf.exists() and pdf.stat().st_mtime >= _P(w).stat().st_mtime - 1:
                if j.get(key) != str(pdf):
                    d = _jhp.leads(); d[jid][key] = str(pdf); d[jid].setdefault(wkey, w); _jhp._save_leads(d)
                continue
            if time.time() - (j.get(f"{key}_pdf_failed_at") or 0) < 600:
                continue
            try:
                r = await asyncio.to_thread(_dtp.convert, w, "pdf", False, "libreoffice")      # made in a temp folder, then put in place
                shutil.move(r["path"], str(pdf))
                os.utime(pdf, None)
                d = _jhp.leads(); d[jid][key] = str(pdf); d[jid].setdefault(wkey, w); d[jid].pop(f"{key}_pdf_failed_at", None)
                _jhp._save_leads(d)
                pages = _jhp.note_pdf_pages(jid, key, pdf)              # Oct 25: one-page check
                logger.info("%s PDF made for %s (%s page%s)", key, j.get("company"), pages, "" if pages == 1 else "s")
            except Exception as e:
                logger.warning("%s PDF for %s failed: %s", key, j.get("company"), e)
                d = _jhp.leads(); d[jid][f"{key}_pdf_failed_at"] = time.time(); _jhp._save_leads(d)
        # (Oct 24, __OWNER__: he previews them in Jarvis and taps Download, which MOVES them into Resume/CoverLetters —
        #  nothing is moved automatically)


async def _jobs_tick() -> None:
    """Career Agent (Oct 22): every morning at 7:15, search LinkedIn for new jobs (read-only, in the background)."""
    n = time.localtime()
    day = time.strftime("%Y-%m-%d")
    try:                                    # resume uploaded but not set yet → use it
        from shared import job_hunt as _jh0
        if not _jh0.base_resume():
            await asyncio.to_thread(_jh0.adopt_uploaded_resume)
    except Exception:
        logger.exception("adopting uploaded resume failed")
    if (n.tm_hour, n.tm_min) >= (7, 15) and n.tm_hour < 21 and day not in _jobs_done:
        _jobs_done.add(day)
        from shared import agenda as _ag, job_hunt as jh, linkedin_web as lw
        if _ag.is_skipped("jobs_hunt") or not lw.logged_in():
            return
        await asyncio.to_thread(jh.start_hunt)      # its own process; card shows WORKING while it runs


_tickets_done: set[str] = set()


async def _tickets_tick() -> None:
    """Coordinator (Oct 22): every morning at 6:45, check SeatGeek for local games under your price limit."""
    n = time.localtime()
    day = time.strftime("%Y-%m-%d")
    if (n.tm_hour, n.tm_min) >= (6, 45) and day not in _tickets_done:
        _tickets_done.add(day)
        from shared import agenda as _ag, tampa_tickets as tt
        if not _ag.is_skipped("tickets"):
            await asyncio.to_thread(tt.refresh)
    # On-demand re-check (used when setting up / fixing the price source): data/tickets_refresh_now
    flag = Path(__file__).resolve().parents[2] / "data" / "tickets_refresh_now"
    if flag.exists():
        try:
            flag.unlink()
        except Exception:
            pass
        import importlib
        from shared import tampa_tickets as tt
        importlib.reload(tt)
        if hasattr(tt, "probe"):
            await asyncio.to_thread(tt.probe)
        await asyncio.to_thread(tt.refresh)

    # One-off calendar deletes __OWNER__ asked for (Oct 23): data/calendar_delete_now.json = [{"title", "date"}]
    # Only an event whose title matches exactly AND is on that date is deleted (a backup is saved first).
    dflag = Path(__file__).resolve().parents[2] / "data" / "calendar_delete_now.json"
    if dflag.exists():
        import json as _jd
        from datetime import datetime as _dt
        try:
            reqs = _jd.loads(dflag.read_text())
        except Exception:
            reqs = []
        try:
            dflag.unlink()
        except Exception:
            pass
        from shared import calendar_book as _cbd
        results = []
        for rq_ in reqs:
            try:
                want = rq_["title"].strip().lower()
                nice = _dt.strptime(rq_["date"], "%Y-%m-%d").strftime("%b %-d")      # "when" reads like "Fri Oct 23 (all day)"
                found = await asyncio.to_thread(_cbd.find, rq_["title"], 3, 3)
                hits = [f for f in found if f["title"].strip().lower() == want and f.get("when", "").split(" (")[0].split(",")[0].endswith(nice)]
                if hits:
                    r_ = await asyncio.to_thread(_cbd.delete_event, hits[0]["event_id"])
                    results.append({"title": rq_["title"], "date": rq_["date"], "deleted": True, "backup": r_.get("backup")})
                else:
                    results.append({"title": rq_["title"], "date": rq_["date"], "deleted": False, "why": "not found",
                                    "seen": [f"{f['title']} — {f.get('when')}" for f in found[:5]]})
            except Exception as e:
                results.append({"title": rq_.get("title"), "deleted": False, "why": f"{type(e).__name__}: {e}"[:200]})
        (dflag.parent / "calendar_delete_result.json").write_text(_jd.dumps({"at": time.strftime("%Y-%m-%d %H:%M"), "results": results}, indent=1))
        globals()["_cal_last"] = 0.0          # refresh the dashboard's calendar on the next pass


async def _growth_tick() -> None:
    """Content Growth (Social Media Manager): every morning at 5:30 the category weights are recalculated from
    our exact views AND the public top Shorts per category (Oct 22: daily); Mondays at 7:45 the weekly report."""
    n = time.localtime()
    day = time.strftime("%Y-%m-%d")
    from shared import content_growth as cg
    if (n.tm_hour, n.tm_min) >= (5, 30) and "q" + day not in _growth_done:
        _growth_done.add("q" + day)
        from shared import agenda as _ag
        if not _ag.is_skipped("growth_rank"):
            await asyncio.to_thread(cg.refresh, True)   # daily: our exact views + what's doing best publicly per category
    if n.tm_hour >= 7 and "g" + day not in _growth_done:      # goal progress (followers + 30-day views), once a day
        _growth_done.add("g" + day)
        from shared import social_goal, agenda as _ag
        if not _ag.is_skipped("goal_check"):
            await asyncio.to_thread(social_goal.status)
    if n.tm_wday == 0 and (n.tm_hour, n.tm_min) >= (7, 45) and "f" + day not in _growth_done:
        _growth_done.add("f" + day)
        from shared import agenda as _ag
        if not _ag.is_skipped("growth_weekly"):
            await asyncio.to_thread(cg.refresh, True)
    # Documenter: video storage cleanup (every 4 weeks, oldest 2 weeks, this Mac only) — checked daily from 3am.
    if n.tm_hour >= 3 and "s" + day not in _growth_done:
        _growth_done.add("s" + day)
        from shared import storage, agenda as _ag
        if _ag.is_skipped("storage_cleanup"):
            return
        r = await asyncio.to_thread(storage.cleanup)
        if r and r.get("removed"):
            try:
                from shared import decisions
                decisions.record("storage", "approved", f"Video cleanup: removed {r['removed']} posted videos ({r['freed_mb']} MB) "
                                 "from this Mac only — still on TikTok and YouTube")
            except Exception:
                pass



def _maybe_write_journal() -> None:
    """The team journal (journal/YYYY-MM-DD.md, see shared/history.py) is
    written at 11:55pm each day, and yesterday's is filled in on startup if
    Jarvis was off at midnight. Built from the logs, so no AI call needed."""
    from shared import history
    now = time.localtime()
    today = time.strftime("%Y-%m-%d", now)
    yesterday = time.strftime("%Y-%m-%d", time.localtime(time.time() - 86400))
    if yesterday not in _journal_written:
        if not (history.JOURNAL / f"{yesterday}.md").exists():
            history.write_daily_journal(yesterday)
            logger.info("wrote team journal for %s", yesterday)
        _journal_written.add(yesterday)
    if (now.tm_hour, now.tm_min) >= (23, 55) and today not in _journal_written:
        history.write_daily_journal(today)
        _journal_written.add(today)
        logger.info("wrote team journal for %s", today)


async def _publish_due_posts() -> None:
    now = time.time()
    due = [
        p for p in state_store.list_social_queue()
        if p.status == "queued" and (p.scheduled_at is None or p.scheduled_at <= now)
    ]
    if not due:
        return

    for post in due:
        try:
            result = actions.publish_social_post(post)
            logger.info("published %s post %s: %s", post.platform, post.id, result)
        except Exception as e:
            post.status = "failed"
            post.error = str(e)
            state_store.upsert_social_post(post)
            logger.exception("failed to publish %s post %s", post.platform, post.id)

    await ws.broadcast_full_snapshot()


async def _post_due_videos() -> None:
    """Approved the social page videos go out at their booked slot (9am, 11:30am, 2pm, 4:30pm, 7pm, 9:30pm)."""
    import os
    if not os.environ.get("ZERNIO_API_KEY"):
        return
    from shared import video_studio as vs
    results = await asyncio.to_thread(vs.post_due)
    for r in results:
        if r.get("rebooked"):
            logger.warning("video %s was missed while the Mac was asleep — moved to the next posting slot", r["draft_id"])
            continue
        if r.get("retrying"):
            logger.warning("video %s post hiccup, retrying in 10 min: %s", r["draft_id"], r["error"])
            continue
        if r.get("error"):
            logger.error("scheduled video %s failed to post: %s", r["draft_id"], r["error"])
            msg = f"Sir, the video “{r.get('title')}” couldn't post at its scheduled time: {r['error'][:160]}"
        else:
            logger.info("posted scheduled video %s", r["draft_id"])
            msg = (f"Sir, “{r.get('title')}” was sent to TikTok and YouTube Shorts. "
                   "I'll confirm once both say it's live.")
        try:
            await ws.broadcast_response_final(msg)
        except Exception:
            pass


_live_last = 0.0
_stats_last = 0.0
_cal_last = 0.0
_recs_last = 0.0
_re_last = 0.0
_paper_last = 0.0


async def _paper_snapshot() -> None:
    """Practice account value every 30 min while the market is open (and once just after the close):
    settles stops/targets, then records account value, cash, each holding and the S&P 500 (SPY) price
    for the Market Analyst's graph."""
    global _paper_last
    import json as _j
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from shared import trading_rules as tr
    n = datetime.now(ZoneInfo("America/New_York"))
    open_now = tr.market_open(n) or (n.weekday() < 5 and n.hour == 16 and n.minute < 30)
    if not open_now or time.time() - _paper_last < 1800:
        return
    _paper_last = time.time()

    def run():
        from bridge.jarvis_bridge.routes_agents import _load_specialists
        _load_specialists()
        import sys
        from shared import trading_accounts as TA
        tt = sys.modules["jarvis_plugin.tools_trading"]
        try:
            spy = float(tt._price("SPY"))
        except Exception:
            spy = None
        for acct in TA.ACCOUNTS:          # both traders: Long-Term Investor and Stockbroker
            TA.monthly_deposit(acct)      # +$100 on the 1st of each month
            with TA.use(acct):
                pf = _j.loads(tt.paper_portfolio({}))
                if "equity" not in pf:
                    continue
                book = tt._book()
                vals = []
                for p in book["open"]:
                    now_px = next((o["now"] for o in pf["open_positions"] if o["id"] == p["id"]), p["entry"])
                    vals.append({"ticker": p["ticker"], "id": p["id"], "price": now_px, "value": round(now_px * p["qty"], 2)})
                tr.snapshot(pf["equity"], pf["cash"], vals, spy, acct, TA.deposited(book))
    await asyncio.to_thread(run)
_re_checks_day = ""


async def _real_estate_tick() -> None:
    """Hourly: re-rank the Lead Tracker (local file, cheap). Once a day: FEMA flood checks (25 leads) and
    listing checks (15 leads) — the best-ranked leads first."""
    global _re_last, _re_checks_day
    if time.time() - _re_last < 3600:
        return
    _re_last = time.time()
    from shared import re_insights as ri
    today = time.strftime("%Y-%m-%d")
    if _re_checks_day != today and time.localtime().tm_hour >= 5:
        _re_checks_day = today
        for fn in (ri.check_flood_zones, ri.check_listings):
            try:
                await asyncio.to_thread(fn)
            except Exception:
                logger.exception("real estate check %s failed", fn.__name__)
    await asyncio.to_thread(ri.analyze)


async def _refresh_ads_recommendations() -> None:
    """Every 6 hours: Google Ads' own Recommendations for both accounts, for the dashboard."""
    global _recs_last
    import os
    if not os.environ.get("GOOGLE_ADS_DEVELOPER_TOKEN") or time.time() - _recs_last < 6 * 3600:
        return
    _recs_last = time.time()
    from shared import ads_recommendations as ar
    await asyncio.to_thread(ar.refresh)
    from shared import ads_analysis as aa
    await asyncio.to_thread(aa.refresh_weekly)
_cal_scan_last = 0.0


async def _calendar_tick() -> None:
    """Every 15 min: cache today's events + birthdays in the next 7 days for the dashboard/briefing.
    Every 30 min: read new emails for real events and add them as SUGGESTIONS (__OWNER__ approves)."""
    global _cal_last, _cal_scan_last
    import json as _j
    from pathlib import Path as _P
    from shared import calendar_book as cb, state_store
    if not any(a.provider == "icloud" for a in state_store.list_mailbox_accounts()):
        return
    root = _P(__file__).resolve().parents[2]
    if time.time() - _cal_last >= 900:
        _cal_last = time.time()
        out = {"updated": time.strftime("%Y-%m-%d %H:%M")}
        try:
            from datetime import datetime
            from shared.clients import icloud_calendar as ical
            now = datetime.now(ical.TZ)
            start = now.replace(hour=0, minute=0, second=0, microsecond=0)
            evs = await asyncio.to_thread(ical.events, 8, start)
            today = start.date().isoformat()
            out["today"] = [e for e in evs if e["date"] == today]
            out["next_7_days"] = evs[:40]
            out["birthdays"] = [e for e in evs if __import__("re").search(r"birthday|b-?day", e["title"], __import__("re").I)]
        except Exception as e:
            out["error"] = f"{type(e).__name__}: {e}"[:300]
            logger.warning("calendar refresh failed: %s", out["error"])
        (root / "data" / "calendar_cache.json").write_text(_j.dumps(out, indent=1, default=str))
    if time.time() - _cal_scan_last >= 1800:
        _cal_scan_last = time.time()
        r = await asyncio.to_thread(cb.scan_emails)
        if r.get("new_suggestions"):
            n = len(r["new_suggestions"])
            try:
                await ws.broadcast_response_final(
                    f"Sir, I found {n} event{'s' if n > 1 else ''} in your email you may want on your calendar: "
                    + "; ".join(f"{x['title']} ({x['start']})" for x in r["new_suggestions"][:3])
                    + ". Approve or skip on the Coordinator card.")
            except Exception:
                pass


async def _refresh_video_stats() -> None:
    """Every 30 minutes: pull TikTok and YouTube views/likes for videos posted in the last 2 weeks."""
    global _stats_last
    import os
    if not os.environ.get("ZERNIO_API_KEY") or time.time() - _stats_last < 1800:
        return
    _stats_last = time.time()
    from shared import video_studio as vs
    if vs.drafts("posted"):
        await asyncio.to_thread(vs.performance, 35)      # the whole month (and a few days back)
        try:   # then the real numbers from TikTok and YouTube themselves (catches re-posted / deleted copies)
            from shared import platform_stats
            r = await asyncio.wait_for(asyncio.to_thread(platform_stats.refresh), 300)
            logger.info("platform stats: %s", r)
        except Exception:
            logger.exception("platform stats refresh failed")
    try:   # TikTok / YouTube's own profile numbers (live video count, followers) — reflects deleted videos
        from shared import social_goal, social_monthly
        f = await asyncio.to_thread(social_goal.followers)
        await asyncio.to_thread(social_monthly.record, f)     # month-by-month views + followers graph (Oct 22)
        try:   # keep the goal numbers (card + briefing) in step when the follower count changes
            import json as _jf
            g = _jf.loads((Path(__file__).resolve().parents[2] / "data" / "social_goal.json").read_text())
            if any(f.get(p) is not None and f.get(p) != (g.get("followers") or {}).get(p) for p in ("tiktok", "youtube")):
                await asyncio.to_thread(social_goal.status, True)
        except Exception:
            logger.exception("goal refresh after follower change failed")
    except Exception:
        logger.exception("couldn't refresh account numbers")


async def _confirm_live_videos() -> None:
    """Every 2 minutes: has TikTok / YouTube actually published what we sent? Tell __OWNER__ either way."""
    global _live_last
    import os
    if not os.environ.get("ZERNIO_API_KEY") or time.time() - _live_last < 120:
        return
    _live_last = time.time()
    from shared import video_studio as vs
    names = {"tiktok": "TikTok", "youtube": "YouTube Shorts"}
    for r in await asyncio.to_thread(vs.confirm_live):
        good = [names.get(k, k) for k, v in r["live"].items() if v["status"] in vs._LIVE_OK or v.get("url")]
        bad = [f"{names.get(k, k)} ({v.get('error') or v['status'] or 'no answer'})" for k, v in r["live"].items()
               if not (v["status"] in vs._LIVE_OK or v.get("url"))]
        msg = f"Sir, “{r['title']}” is "
        msg += ("live on " + " and ".join(good) + "." if good else "not live yet.")
        if bad:
            msg += " Problem: " + "; ".join(bad)[:220] + (" — still not confirmed after 24 hours." if r.get("gave_up") else "")
        logger.info("video live check %s: %s", r["draft_id"], r["live"])
        try:
            await ws.broadcast_response_final(msg)
        except Exception:
            pass


_ads_last = 0.0


async def _refresh_ads_daily() -> None:
    """Today's (and the last 7 days') Google Ads numbers for the dashboard, every 5 minutes (as fresh as Google allows)."""
    global _ads_last
    import os
    if time.time() - _ads_last < 5 * 60 or not os.environ.get("GOOGLE_ADS_DEVELOPER_TOKEN"):
        return
    _ads_last = time.time()
    from shared import ads_analysis as aa
    await asyncio.to_thread(aa.refresh_daily, 7)


_reply_last = 0.0


async def _refresh_reply_queue() -> None:
    """Emails from people he knows that he's read but not answered — every 15 minutes."""
    global _reply_last
    if time.time() - _reply_last < 15 * 60:
        return
    _reply_last = time.time()
    from shared import reply_queue as rq
    await asyncio.to_thread(rq.refresh)

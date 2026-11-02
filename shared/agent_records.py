"""Exact, verified records of what each agent has done (Oct 24, 2026).

__OWNER__ (Oct 24): "I don't want Jarvis to ever be wrong when I ask about something one of the agents has done."
So Jarvis never counts, adds up or remembers agent activity himself. This module reads the real logs and data files,
does every count and total IN CODE, in __OWNER__'s local time, and hands Jarvis a block of facts to answer from:

  facts(question)              -> text block for a question (period + agents worked out from the wording)
  records(agent, start, end)   -> the same for an explicit agent / date range (the agent_records tool)

Sources (nothing else is used, nothing is estimated):
  logs/specialists.jsonl   every job each agent ran: when, what it was asked, its answer, actions taken
  social/drafts/*/draft.json  videos: made, approved, posted (local time), live on TikTok / YouTube
  data/platform_videos.json   official TikTok + YouTube API: what is actually live, with views
  logs/email_actions.jsonl    Coordinator's inbox actions (archive / label / trash / send ...)
  logs/calendar_changes.jsonl Coordinator's calendar adds / changes / deletes
  data/ticket_decisions.json  Yes / No on games
  data/swing/paper_trading.json  Stockbroker's practice trades, standing orders, deposits
  logs/leads_changes.jsonl    Real Estate Analyst's additions to the Lead Tracker
  data/jobs/leads.json + applications.json  Career Agent's jobs found and applications
  data/fantasy/recommendations.jsonl  Fantasy Football advice given
  approvals (state store)     anything that waited for __OWNER__'s approval and what he decided
"""
from __future__ import annotations

import json
import re
import time
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOGS = ROOT / "logs"
DATA = ROOT / "data"

TITLES = {
    "executive_assistant": "Coordinator", "social_media_manager": "Social Media Manager",
    "ads_strategist": "Ads Strategist", "real_estate_analyst": "Real Estate Analyst",
    "career_agent": "Career Agent", "swing_trader": "Stockbroker", "fantasy_football": "Fantasy Football",
    "documentor": "Documenter", "jarvis": "Jarvis",
}
ALIASES = {
    "social_media_manager": r"social|video|videos|tiktok|youtube|shorts|post|posts|posted|posting|views|followers",
    "executive_assistant": r"coordinator|e-?mails?|inbox|calendar|games?|tickets?|reply|replies|archiv|bills?",
    "ads_strategist": r"\bads?\b|google ads|campaigns?|spend|cpc|ga4|analytics",
    "real_estate_analyst": r"real estate|leads?\b|leads 2026|propert|scan|owners?|wholesal",
    "swing_trader": r"stock ?broker|stocks?|trades?|trading|traded|portfolio|orders?|spy|shares|profit|practice money",
    "career_agent": r"career|jobs?\b|linkedin|resume|cover letter|applications?|applied|hiring",
    "fantasy_football": r"fantasy|lineup|waiver|football team|co-?manager",
    "documentor": r"documenter|documentor|journal|scorecard|open items|build overview|library",
}
WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"]

# A question is about agent activity when it names an agent / their work, or asks what was done
ACTIVITY = re.compile(
    r"\b(did|done|has|have|was|were|made|posted|sent|added|found|traded|bought|sold|closed|opened|applied|archived|labell?ed|"
    r"trashed|deleted|scheduled|booked|deposited|gained|lost|earned|"
    r"how many|how much|when|what time|which|happened|results?|report|update|status|progress|worked|finished|"
    r"today|yesterday|tonight|this morning|last night|this week|last week|this month|last month|so far|recent|latest|"
    + "|".join(WEEKDAYS) + r")\b", re.I)


def _j(p: Path, default):
    try:
        return json.loads(p.read_text())
    except Exception:
        return default


def _jsonl(p: Path) -> list[dict]:
    out = []
    try:
        for line in p.read_text(errors="ignore").splitlines():
            try:
                out.append(json.loads(line))
            except Exception:
                pass
    except Exception:
        pass
    return out


def _cut(s, n: int) -> str:
    s = " ".join(str(s or "").split())
    return s if len(s) <= n else s[: n - 1] + "…"


def _day(s: str) -> str:
    """'2026-10-23 09:01' -> 'Fri Oct 23 9:01 AM' (local text already)."""
    try:
        dt = datetime.strptime(str(s)[:16], "%Y-%m-%d %H:%M")
        return dt.strftime("%a %b %-d %-I:%M %p")
    except Exception:
        try:
            return datetime.strptime(str(s)[:10], "%Y-%m-%d").strftime("%a %b %-d")
        except Exception:
            return str(s)


def _local(ts) -> str:
    """Any timestamp we store (local 'YYYY-MM-DD HH:MM', epoch seconds, or UTC ISO '…Z') -> local 'YYYY-MM-DD HH:MM'."""
    if ts is None or ts == "":
        return ""
    s = str(ts)
    if s.isdigit():
        return time.strftime("%Y-%m-%d %H:%M", time.localtime(int(s)))
    if "T" in s and (s.endswith("Z") or "+" in s[10:] or s[19:20] == "-"):
        try:
            return datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone().strftime("%Y-%m-%d %H:%M")
        except Exception:
            pass
    return s.replace("T", " ")[:16]


# ---------- period ----------

def period_from(question: str, today: date | None = None) -> tuple[date, date, str]:
    """Works out which days the question is about. Returns (first day, last day, words). Default: the last 7 days."""
    q = (question or "").lower()
    t = today or date.today()
    m = re.search(r"\b(20\d\d)-(\d\d)-(\d\d)\b", q)
    if m:
        d = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        return d, d, d.strftime("%a %b %-d")
    m = re.search(r"\b(" + "|".join(x[:3] for x in MONTHS) + r")[a-z]*\.? (\d{1,2})(st|nd|rd|th)?\b", q)
    if m:
        mo = [x[:3] for x in MONTHS].index(m.group(1)) + 1
        d = date(t.year, mo, int(m.group(2)))
        if d > t:
            d = date(t.year - 1, mo, int(m.group(2)))
        return d, d, d.strftime("%a %b %-d")
    m = re.search(r"\b(\d{1,2})/(\d{1,2})\b", q)
    if m and 1 <= int(m.group(1)) <= 12 and 1 <= int(m.group(2)) <= 31:
        d = date(t.year, int(m.group(1)), int(m.group(2)))
        return d, d, d.strftime("%a %b %-d")
    if re.search(r"\byesterday|last night\b", q):
        d = t - timedelta(days=1)
        return d, d, f"yesterday ({d.strftime('%a %b %-d')})"
    if re.search(r"\btoday|tonight|this morning|so far today\b", q):
        return t, t, f"today ({t.strftime('%a %b %-d')})"
    m = re.search(r"\b(?:last|past) (\d{1,2}) days\b", q)
    if m:
        a = t - timedelta(days=int(m.group(1)) - 1)
        return a, t, f"the last {m.group(1)} days ({a.strftime('%a %b %-d')} – {t.strftime('%a %b %-d')})"
    if "last week" in q:
        a = t - timedelta(days=t.weekday() + 7)
        return a, a + timedelta(days=6), f"last week ({a.strftime('%a %b %-d')} – {(a + timedelta(days=6)).strftime('%a %b %-d')})"
    if "this week" in q:
        a = t - timedelta(days=t.weekday())
        return a, t, f"this week so far ({a.strftime('%a %b %-d')} – {t.strftime('%a %b %-d')})"
    if "last month" in q:
        first = (t.replace(day=1) - timedelta(days=1)).replace(day=1)
        last = t.replace(day=1) - timedelta(days=1)
        return first, last, f"last month ({first.strftime('%B %Y')})"
    if "this month" in q or re.search(r"\bin (" + "|".join(MONTHS) + r")\b", q):
        m2 = re.search(r"\bin (" + "|".join(MONTHS) + r")\b", q)
        if m2:
            mo = MONTHS.index(m2.group(1)) + 1
            y = t.year if mo <= t.month else t.year - 1
            first = date(y, mo, 1)
            last = (date(y + (mo == 12), mo % 12 + 1, 1) - timedelta(days=1))
            return first, min(last, t), f"{first.strftime('%B %Y')}" + (" so far" if last >= t else "")
        return t.replace(day=1), t, f"this month so far ({t.strftime('%B')})"
    for i, wd in enumerate(WEEKDAYS):
        if re.search(rf"\b{wd}\b", q):
            back = (t.weekday() - i) % 7
            if "last " + wd in q and back == 0:
                back = 7
            d = t - timedelta(days=back)
            return d, d, d.strftime("%A %b %-d")
    a = t - timedelta(days=6)
    return a, t, f"the last 7 days ({a.strftime('%a %b %-d')} – {t.strftime('%a %b %-d')})"


def agents_from(question: str) -> list[str]:
    q = (question or "").lower()
    hits = [k for k, rx in ALIASES.items() if re.search(rx, q)]
    return hits or list(ALIASES)


TEAM = re.compile(r"\b(agents?|team|everyone|anybody|anyone|the guys|each of them|all of them)\b", re.I)


def is_activity_question(question: str) -> bool:
    """True when __OWNER__ asks what an agent / the team did (not when he asks for something new to be done,
    and not for general questions like the weather)."""
    q = question or ""
    if not ACTIVITY.search(q):
        return False
    return bool(TEAM.search(q)) or any(re.search(rx, q, re.I) for rx in ALIASES.values())


# ---------- per-agent records ----------

def _in(ts_local: str, a: date, b: date) -> bool:
    d = ts_local[:10]
    return a.isoformat() <= d <= b.isoformat()


def _days(a: date, b: date) -> list[date]:
    return [a + timedelta(days=i) for i in range((b - a).days + 1)]


def _runs(key: str, a: date, b: date) -> list[dict]:
    return [r for r in _jsonl(LOGS / "specialists.jsonl") if r.get("key") == key and _in(str(r.get("ts", "")), a, b)]


def _runs_lines(key: str, a: date, b: date, limit: int = 10) -> list[str]:
    rs = sorted(_runs(key, a, b), key=lambda r: r.get("ts", ""))
    out = [f"  Jobs it ran: EXACTLY {len(rs)}" + (" (most recent shown)" if len(rs) > limit else "")]
    for r in rs[-limit:]:
        acts = sorted(set(r.get("actions_taken") or []))
        out.append(f"   - {_day(r.get('ts'))}: asked “{_cut(r.get('request'), 130)}” → {_cut(r.get('answer'), 260) or '(no answer recorded)'}"
                   + (f" [actions: {', '.join(acts)[:120]}]" if acts else ""))
    return out


def _social(a: date, b: date) -> list[str]:
    from shared import video_studio as vs
    ds = vs.drafts()
    out = []
    posted = sorted((d for d in ds if d.get("status") == "posted" and _in(d.get("posted") or "", a, b)), key=lambda d: d.get("posted"))
    out.append(f"  Videos posted: EXACTLY {len(posted)} in total")
    for day in _days(a, b):
        ps = [d for d in posted if (d.get("posted") or "").startswith(day.isoformat())]
        if not ps and a != b:
            continue
        def live(d, k):
            v = (d.get("live") or {}).get(k) or {}
            return "live" if (v.get("url") or v.get("status") in ("published", "posted", "live")) else (v.get("status") or "not confirmed yet")
        out.append(f"   {day.strftime('%a %b %-d')}: EXACTLY {len(ps)} posted"
                   + ("".join(f"\n     - {d['posted'][11:16]} “{d.get('title')}” — TikTok: {live(d, 'tiktok')}, YouTube: {live(d, 'youtube')}" for d in ps)))
    made = [d for d in ds if _in(d.get("created") or "", a, b)]
    out.append(f"  Videos made (drafts created): EXACTLY {len(made)}"
               + (" — now: " + ", ".join(f"{n} {s.replace('_', ' ')}" for s, n in sorted({d.get('status'): sum(1 for x in made if x.get('status') == d.get('status')) for d in made}.items())) if made else ""))
    pv = _j(DATA / "platform_videos.json", {})
    for k, name in (("tiktok", "TikTok"), ("youtube", "YouTube")):
        vids = (pv.get(k) or {}).get("videos") or []
        inp = [v for v in vids if _in(_local(v.get("created")), a, b)]
        if inp or k in pv:
            out.append(f"  {name} (official API, checked {(pv.get(k) or {}).get('updated') or '?'}): {len(inp)} videos published in this period, "
                       f"{sum(int(v.get('views') or 0) for v in inp):,} views on them so far; {len(vids)} live on the channel in total")
    failed = [d for d in ds if d.get("status") in ("failed", "post_failed") and _in(d.get("posted") or d.get("created") or "", a, b)]
    if failed:
        out.append(f"  Posting problems: {len(failed)} — " + "; ".join(f"“{d.get('title')}”" for d in failed[:5]))
    try:
        sched = vs.scheduled_posts()
        out.append(f"  Scheduled next (right now): {len(sched)}" + (": " + "; ".join(f"“{v['title']}” {v.get('posts_at')}" for v in sched[:4]) if sched else ""))
        out.append(f"  Waiting for __OWNER__'s review (right now): {len(vs.drafts('pending_review'))}")
    except Exception:
        pass
    return out


def _coordinator(a: date, b: date) -> list[str]:
    out = []
    ea = [r for r in _jsonl(LOGS / "email_actions.jsonl") if _in(str(r.get("ts", "")), a, b)]
    counts: dict = {}
    for r in ea:
        counts[r.get("action")] = counts.get(r.get("action"), 0) + 1
    out.append(f"  Inbox actions: EXACTLY {len(ea)}" + (" — " + ", ".join(f"{n} {k}" for k, n in sorted(counts.items())) if ea else ""))
    for r in [x for x in ea if x.get("action") not in ("archive",)][-6:]:
        out.append(f"   - {_day(r.get('ts'))}: {r.get('action')} “{_cut(r.get('subject'), 70)}” from {_cut(r.get('from'), 40)}")
    cc = [r for r in _jsonl(LOGS / "calendar_changes.jsonl") if _in(str(r.get("ts", "")), a, b)]
    out.append(f"  Calendar changes: EXACTLY {len(cc)}")
    for r in cc[-8:]:
        out.append(f"   - {_day(r.get('ts'))}: {r.get('action')} “{r.get('title')}” ({r.get('when')})" + (f" — {r['source']}" if r.get("source") else ""))
    td = _j(DATA / "ticket_decisions.json", {})
    tdec = [v for v in td.values() if isinstance(v, dict) and _in(str(v.get("at", "")), a, b)]
    if tdec:
        out.append(f"  Game decisions by __OWNER__: {sum(1 for v in tdec if v.get('decision') == 'yes')} Yes, {sum(1 for v in tdec if v.get('decision') == 'no')} No")
    return out


def _stockbroker(a: date, b: date) -> list[str]:
    book = _j(DATA / "swing" / "paper_trading.json", {})
    out = []
    opened = [c for c in (book.get("closed") or []) + (book.get("open") or []) if _in(str(c.get("opened", "")), a, b)]
    closed = [c for c in (book.get("closed") or []) if _in(str(c.get("closed", "")), a, b)]
    out.append(f"  Practice trades opened: EXACTLY {len(opened)}; closed: EXACTLY {len(closed)}; "
               f"profit/loss on the closed ones: {'+' if sum(c.get('pnl') or 0 for c in closed) >= 0 else '-'}${abs(sum(c.get('pnl') or 0 for c in closed)):.2f}")
    for c in sorted(closed, key=lambda c: c.get("closed", ""))[-8:]:
        out.append(f"   - {c.get('ticker')} {c.get('side')}: opened {_day(c.get('opened'))} at ${c.get('entry')}, closed {_day(c.get('closed'))} at ${c.get('exit')}, "
                   f"{'+' if (c.get('pnl') or 0) >= 0 else '-'}${abs(c.get('pnl') or 0):.2f} — {_cut(c.get('reason'), 90)}")
    for c in [c for c in opened if c not in closed and c in (book.get("open") or [])]:
        out.append(f"   - still open: {c.get('ticker')} {c.get('side')} opened {_day(c.get('opened'))} at ${c.get('entry')}")
    placed = [o for o in (book.get("orders") or []) if _in(str(o.get("placed", "")), a, b)]
    out.append(f"  Standing orders placed in this period: EXACTLY {len(placed)}; standing orders right now: {len(book.get('orders') or [])}; open trades right now: {len(book.get('open') or [])}")
    for o in (book.get("orders") or [])[:6]:
        out.append(f"   - {o.get('ticker')} {o.get('side')} if price crosses ${o.get('trigger')} (size ${o.get('size_usd')}, placed {_day(o.get('placed'))}, expires {o.get('expires')})")
    dep = [d for d in book.get("deposits") or [] if _in(str(d.get("date", "")), a, b)]
    if dep:
        out.append("  Practice money added: " + "; ".join(f"${d.get('amount')} on {d.get('date')} ({d.get('note')})" for d in dep))
    out.append(f"  Practice account right now: cash ${book.get('cash', 0):.2f}, started with ${book.get('start_cash', 0):.2f} on {book.get('started')}")
    return out


def _real_estate(a: date, b: date) -> list[str]:
    allch = [r for r in _jsonl(LOGS / "leads_changes.jsonl") if _in(str(r.get("ts", "")), a, b)]
    ch = [r for r in allch if r.get("added")]                       # times leads were actually added
    other = [r for r in allch if not r.get("added")]                # housekeeping (formula repairs, fills, approvals)
    added = sum(len(r.get("added") or []) for r in ch)
    out = [f"  Leads added to the Lead Tracker: EXACTLY {added}, in {len(ch)} batch(es)"
           + (f"; plus {len(other)} other sheet change(s) (repairs / filled-in details, no new leads)" if other else "")]
    for r in ch[-8:]:
        n = len(r.get("added") or [])
        said = re.search(r"added (\d+) leads", str(r.get("change") or ""))
        note = (f" (the log text says {said.group(1)}, but only {n} were actually written — the sheet ran out of empty rows)"
                if said and int(said.group(1)) != n else "")
        out.append(f"   - {_day(r.get('ts'))}: {n} lead(s) added" + (f" by {r.get('change').split('(')[-1].rstrip(')')}" if "(" in str(r.get("change")) else "") + note)
    try:
        from shared import leads_book as lb
        rd = lb.read(limit=1000)
        full = int(rd.get("next_empty_row") or 0) > lb.LAST_ROW
        out.append(f"  the Lead Tracker right now: {rd.get('count')} leads in the sheet" + (f" — the sheet is FULL (its prepared rows end at row {lb.LAST_ROW}); new leads can't be added until more rows are added" if full else f"; next empty row {rd.get('next_empty_row')} of {lb.LAST_ROW}"))
    except Exception:
        pass
    return out


def _career(a: date, b: date) -> list[str]:
    leads = _j(DATA / "jobs" / "leads.json", {})
    rows = list(leads.values()) if isinstance(leads, dict) else (leads or [])
    found = [j for j in rows if _in(str(j.get("found", "")), a, b)]
    st: dict = {}
    for j in found:
        st[j.get("status")] = st.get(j.get("status"), 0) + 1
    out = [f"  LinkedIn jobs found: EXACTLY {len(found)}" + (" — " + ", ".join(f"{n} {k}" for k, n in sorted(st.items(), key=lambda x: str(x[0]))) if found else "")]
    for j in found[:6]:
        out.append(f"   - {j.get('title')} at {j.get('company')} ({j.get('where') or j.get('location')}), found {_day(j.get('found'))}")
    apps = _j(DATA / "jobs" / "applications.json", [])
    apps = list(apps.values()) if isinstance(apps, dict) else (apps or [])
    ap = [x for x in apps if _in(str(x.get("applied") or x.get("date") or ""), a, b)]
    out.append(f"  Applications __OWNER__ submitted: EXACTLY {len(ap)} in this period; {len(apps)} on record in total")
    for x in ap[:6]:
        out.append(f"   - {x.get('title')} at {x.get('company')} on {x.get('applied') or x.get('date')} ({x.get('status')})")
    return out


def _fantasy(a: date, b: date) -> list[str]:
    rec = [r for r in _jsonl(DATA / "fantasy" / "recommendations.jsonl") if _in(str(r.get("ts", "")), a, b)]
    out = [f"  Advice given: EXACTLY {len(rec)}"]
    for r in rec[-5:]:
        out.append(f"   - {_day(r.get('ts'))} ({r.get('kind')}): {_cut(r.get('summary'), 200)}")
    return out


def _ads(a: date, b: date) -> list[str]:
    d = _j(DATA / "ads_daily.json", {})
    out = []
    for acc in (d.get("accounts") or {}).values():
        days = [x for x in acc.get("days") or [] if a.isoformat() <= str(x.get("date")) <= b.isoformat()]
        if not days:
            continue
        cost = sum(float(x.get("cost") or 0) for x in days)
        sales = sum(float(x.get("sales") or 0) for x in days)
        clicks = sum(int(x.get("clicks") or 0) for x in days)
        out.append(f"  {acc.get('business')} (Google Ads data pulled {d.get('updated')}): spend ${cost:,.2f}, sales {sales:g}, clicks {clicks}"
                   + (f", cost per sale ${cost / sales:,.2f}" if sales else ", no sales") + f" over {len(days)} day(s)")
        if a != b:
            for x in sorted(days, key=lambda x: x.get("date")):
                out.append(f"   - {x.get('date')}: spend ${float(x.get('cost') or 0):,.2f}, sales {float(x.get('sales') or 0):g}, clicks {x.get('clicks')}")
    if not out:
        out.append("  No Google Ads day-by-day data saved for this period (only the last 7 days are kept).")
    return out


EXTRA = {"ads_strategist": _ads, "social_media_manager": _social, "executive_assistant": _coordinator, "swing_trader": _stockbroker,
         "real_estate_analyst": _real_estate, "career_agent": _career, "fantasy_football": _fantasy}


def records(agents: list[str] | None, a: date, b: date, words: str | None = None, detail: bool = True) -> str:
    agents = agents or list(ALIASES)
    words = words or (a.strftime("%a %b %-d") if a == b else f"{a.strftime('%a %b %-d')} – {b.strftime('%a %b %-d')}")
    lines = [f"VERIFIED RECORDS — {words}, __OWNER__'s local time. Every number below was counted by code from the agents' own logs "
             f"(checked {time.strftime('%-I:%M %p')})."]
    for k in agents:
        lines.append(f"{TITLES.get(k, k)}:")
        if k in EXTRA:
            try:
                lines += EXTRA[k](a, b)
            except Exception as e:
                lines.append(f"  (couldn't read its records: {type(e).__name__}: {_cut(e, 120)})")
        try:
            lines += _runs_lines(k, a, b, limit=8 if detail else 3)
        except Exception as e:
            lines.append(f"  (couldn't read its job log: {type(e).__name__})")
    try:
        from shared import history
        s, e = time.mktime(a.timetuple()), time.mktime((b + timedelta(days=1)).timetuple())
        ap = history.approvals(s, e)
        if ap:
            lines.append(f"Approvals in this period: EXACTLY {len(ap)} — "
                         + ", ".join(f"{n} {st}" for st, n in sorted({x['status']: sum(1 for y in ap if y['status'] == x['status']) for x in ap}.items())))
            for x in ap[-6:]:
                lines.append(f"  - {_day(x['when'])}: {x['kind']} — {_cut(x['summary'], 120)} → {x['status']}")
    except Exception:
        pass
    return "\n".join(lines)


def facts(question: str) -> str | None:
    """The verified block for a question about agent activity, or None if it isn't one."""
    if not is_activity_question(question):
        return None
    a, b, words = period_from(question)
    ags = agents_from(question)
    txt = records(ags, a, b, words, detail=len(ags) <= 3)
    return txt[:9000]

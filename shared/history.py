"""The team's permanent record — what every specialist did, what was queued
for approval, and what went out on social — plus a human-readable daily
journal in journal/YYYY-MM-DD.md.

Recording is done by code, not by an AI remembering to write things down:
every specialist run is logged by specialists.py, approvals and posts live in
the SQLite store. The Documenter specialist reads from here, and the bridge
writes each day's journal automatically just before midnight.
"""
from __future__ import annotations

import json
import time
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUN_LOG = ROOT / "logs" / "specialists.jsonl"
JOURNAL = ROOT / "journal"
NOTES = JOURNAL / "notes"
RESEARCH = JOURNAL / "research"

TITLES = {
    "ads_strategist": "Ads Strategist", "real_estate_analyst": "Real Estate Analyst",
    "executive_assistant": "Coordinator", "research_analyst": "Research Analyst",
    "market_analyst": "Market Analyst (retired)", "swing_trader": "Stockbroker", "social_media_manager": "Social Media Manager",
    "documentor": "Documenter", "career_agent": "Career Agent",
}


def _ts(s: str) -> float:
    try:
        return time.mktime(time.strptime(s, "%Y-%m-%d %H:%M:%S"))
    except Exception:
        return 0.0


def day_bounds(date: str) -> tuple[float, float]:
    d = datetime.strptime(date, "%Y-%m-%d")
    return d.timestamp(), (d + timedelta(days=1)).timestamp()


def read_runs(since: float = 0, until: float | None = None, key: str | None = None,
              contains: str | None = None) -> list[dict]:
    if not RUN_LOG.exists():
        return []
    out = []
    for line in RUN_LOG.read_text(errors="replace").splitlines():
        try:
            e = json.loads(line)
        except Exception:
            continue
        t = _ts(e.get("ts", ""))
        k = e.get("key") or next((kk for kk, v in TITLES.items() if v == e.get("specialist")), e.get("specialist"))
        if t < since or (until and t >= until) or (key and k != key):
            continue
        if contains and contains.lower() not in json.dumps(e).lower():
            continue
        e["key"] = k
        out.append(e)
    return out


def approvals(since: float = 0, until: float | None = None) -> list[dict]:
    from shared import state_store
    rows = []
    for status in ("pending", "approved", "rejected"):
        for a in state_store.list_pending_approvals(status=status):
            if a.created_at >= since and (until is None or a.created_at < until):
                rows.append({"when": time.strftime("%Y-%m-%d %H:%M", time.localtime(a.created_at)),
                             "kind": a.kind, "summary": a.summary, "status": a.status,
                             "resolved": time.strftime("%Y-%m-%d %H:%M", time.localtime(a.resolved_at)) if a.resolved_at else None})
    return sorted(rows, key=lambda r: r["when"])


def social_posts(since: float = 0, until: float | None = None) -> list[dict]:
    from shared import state_store
    rows = []
    for p in state_store.list_social_queue():
        t = p.posted_at or p.scheduled_at or 0
        if t and (t < since or (until and t >= until)):
            continue
        rows.append({"platform": p.platform, "account": p.account_id, "status": p.status,
                     "when": time.strftime("%Y-%m-%d %H:%M", time.localtime(t)) if t else "not scheduled",
                     "caption": p.caption[:140], "error": p.error})
    return rows


def add_note(text: str, date: str | None = None) -> Path:
    date = date or time.strftime("%Y-%m-%d")
    NOTES.mkdir(parents=True, exist_ok=True)
    p = NOTES / f"{date}.md"
    with open(p, "a") as f:
        f.write(f"- {time.strftime('%H:%M')} {text.strip()}\n")
    return p


def save_research(title: str, report: str, sources: list[str] | None = None) -> Path:
    import re as _re
    RESEARCH.mkdir(parents=True, exist_ok=True)
    slug = _re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:60] or "research"
    p = RESEARCH / f"{time.strftime('%Y-%m-%d')}-{slug}.md"
    body = f"# {title}\n\n_{time.strftime('%A, %B %d, %Y %H:%M')} · Research Analyst_\n\n{report.strip()}\n"
    if sources:
        body += "\n## Sources\n" + "\n".join(f"- {s}" for s in sources) + "\n"
    p.write_text(body)
    return p


def research_for(date: str) -> list[Path]:
    return sorted(RESEARCH.glob(f"{date}-*.md")) if RESEARCH.exists() else []


# ---- open items ------------------------------------------------------------------

OPEN = ROOT / "data" / "open_items.json"


def _open_load() -> list[dict]:
    try:
        return json.loads(OPEN.read_text())
    except Exception:
        return []


def open_add(text: str, due: str | None = None, source: str = "__OWNER__") -> dict:
    items = _open_load()
    item = {"id": f"{int(time.time()) % 100000:05d}", "text": text.strip(), "due": due, "source": source,
            "added": time.strftime("%Y-%m-%d %H:%M"), "done": None}
    items.append(item)
    OPEN.parent.mkdir(exist_ok=True)
    OPEN.write_text(json.dumps(items, indent=1))
    return item


def open_done(item_id: str, note: str = "") -> dict | None:
    items = _open_load()
    for it in items:
        if it["id"] == item_id and not it.get("done"):
            it["done"] = time.strftime("%Y-%m-%d %H:%M")
            it["done_note"] = note
            OPEN.write_text(json.dumps(items, indent=1))
            return it
    return None


def open_items() -> list[dict]:
    """Everything outstanding: __OWNER__'s/agents' follow-ups plus live items
    pulled from the system (approvals waiting, videos to review, owners looked
    up but not yet contacted)."""
    out = [{**i, "kind": "follow-up"} for i in _open_load() if not i.get("done")]
    try:
        for a in approvals():
            if a["status"] == "pending":
                out.append({"id": None, "kind": "approval waiting", "text": a["summary"], "added": a["when"]})
    except Exception:
        pass
    try:
        from shared import video_studio
        for d in video_studio.drafts("pending_review"):
            out.append({"id": d["id"], "kind": "video to review", "text": f"{d['title']} — {d['video']}", "added": d["created"]})
    except Exception:
        pass
    try:
        log = ROOT / "logs" / "skiptrace.jsonl"
        done_text = " ".join(i["text"].lower() for i in _open_load() if i.get("done"))
        for l in (log.read_text().splitlines() if log.exists() else []):
            e = json.loads(l)
            if e.get("ran") and (e.get("owner") or "").lower() not in done_text:
                out.append({"id": None, "kind": "owner to contact", "text": f"Contact {e.get('owner')} about {e.get('address')}",
                            "added": e["ts"][:16]})
    except Exception:
        pass
    return out


def build_daily_journal(date: str) -> str:
    start, end = day_bounds(date)
    runs = read_runs(start, end)
    try:
        appr = approvals(start, end)
        posts = social_posts(start, end)
    except Exception as e:  # store unavailable — still write what we have
        appr, posts = [], []
    lines = [f"# Jarvis team journal — {datetime.strptime(date, '%Y-%m-%d').strftime('%A, %B %d, %Y')}", ""]
    by = {}
    for r in runs:
        by.setdefault(r["key"], []).append(r)
    lines.append(f"{len(runs)} specialist task(s), {len(appr)} approval request(s), {len(posts)} social post(s).")
    lines.append("")
    lines.append("## Specialist work")
    if not runs:
        lines.append("No specialist tasks.")
    for key, rs in by.items():
        lines += ["", f"### {TITLES.get(key, key)} ({len(rs)})"]
        for r in rs:
            hhmm = r.get("ts", "")[11:16]
            lines.append(f"- **{hhmm}** — {r.get('request', '').strip()[:200]}")
            if r.get("error"):
                lines.append(f"  - Failed: {r['error'][:200]}")
            else:
                ans = " ".join((r.get("answer") or "").split())
                lines.append(f"  - Result: {ans[:400]}{'…' if len(ans) > 400 else ''}")
                if r.get("actions_taken"):
                    lines.append(f"  - Actions: {', '.join(r['actions_taken'])}")
    try:
        from shared.clients.google_ads_policy import read_changes
        changes = read_changes(start, end)
    except Exception:
        changes = []
    lines += ["", "## Ad account changes"]
    for c in changes:
        what = "; ".join(f"'{x['from']}' -> '{x['to']}'" for x in c.get("changes", []))
        state = "applied" if c.get("applied") else f"FAILED ({c.get('error', '')[:120]})"
        lines.append(f"- {c['ts'][11:16]} · {c.get('account')} · ad {c.get('ad_id')} ({c.get('campaign')}) · policy fix {state}: {what}")
    if not changes:
        lines.append("None.")
    try:
        from shared.email_triage import read_actions
        acts = read_actions(start, end)
    except Exception:
        acts = []
    lines += ["", "## Inbox tidying"]
    if acts:
        arch = sum(1 for a in acts if a.get("action") == "archive")
        lab = len(acts) - arch
        lines.append(f"- Archived {arch} promotional email(s), labeled {lab} email(s). Nothing deleted.")
    else:
        lines.append("None.")
    lines += ["", "## Approvals"]
    lines += [f"- {a['when']} · {a['kind']} · {a['status']} — {a['summary']}" for a in appr] or ["None."]
    lines += ["", "## Social posts"]
    lines += [f"- {p['when']} · {p['platform']} ({p['account']}) · {p['status']} — {p['caption']}"
              + (f" (error: {p['error']})" if p.get("error") else "") for p in posts] or ["None."]
    try:
        book = json.loads((ROOT / "data" / "paper_trading.json").read_text())
        opened = [p for p in book.get("open", []) + book.get("closed", []) if p.get("opened", "").startswith(date)]
        closed = [p for p in book.get("closed", []) if str(p.get("closed", "")).startswith(date)]
    except Exception:
        opened, closed = [], []
    lines += ["", "## Paper trading (practice account)"]
    for p in opened:
        lines.append(f"- Opened {p['side']} {p['ticker']} at {p['entry']} (stop {p['stop']}, target {p['target']}, {p['horizon']}): {p.get('thesis', '')[:150]}")
    for p in closed:
        lines.append(f"- Closed {p['ticker']} at {p['exit']} — {p['reason']}, P&L ${p['pnl']} ({p.get('r_multiple')}R)")
    if not opened and not closed:
        lines.append("No trades.")
    lines += ["", "## Open items (end of day)"]
    items = open_items()
    lines += [f"- [{i['kind']}] {i['text']}" + (f" (due {i['due']})" if i.get("due") else "") for i in items] or ["Nothing outstanding."]
    reports = research_for(date)
    lines += ["", "## Research reports"]
    for rp in reports:
        first = rp.read_text().splitlines()[0].lstrip("# ").strip()
        lines.append(f"- {first} — research/{rp.name}")
    if not reports:
        lines.append("None.")
    notes = NOTES / f"{date}.md"
    if notes.exists() and notes.read_text().strip():
        lines += ["", "## Notes", notes.read_text().rstrip()]
    return "\n".join(lines) + "\n"


def save_weekly(text: str) -> Path:
    d = JOURNAL / "weekly"
    d.mkdir(parents=True, exist_ok=True)
    p = d / f"{time.strftime('%Y')}-week-{time.strftime('%V')}.md"
    p.write_text(f"# Weekly summary — week of {time.strftime('%B %d, %Y')}\n\n{text.strip()}\n")
    return p


def write_daily_journal(date: str | None = None) -> Path:
    date = date or time.strftime("%Y-%m-%d")
    JOURNAL.mkdir(parents=True, exist_ok=True)
    p = JOURNAL / f"{date}.md"
    p.write_text(build_daily_journal(date))
    return p

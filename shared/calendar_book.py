"""Coordinator's calendar work on top of shared/clients/icloud_calendar.py.

- add(): __OWNER__ asked for it -> goes straight onto his main Apple Calendar.
- scan_emails(): every 30 min, emails that look like real events for him (flights, appointments,
  reservations, interviews, invitations, tickets, events near him) are read and turned into
  PROPOSALS on the dashboard. Nothing from email is added until he taps Approve.
- upcoming_birthdays(): birthday events in the next N days, for reminders and the morning briefing.
"""
from __future__ import annotations

import json
import re
import time
import uuid
from datetime import datetime, timedelta
from pathlib import Path

from shared.clients import icloud_calendar as ical

ROOT = Path(__file__).resolve().parents[1]
PENDING = ROOT / "data" / "calendar_pending.json"
SEEN = ROOT / "data" / "calendar_seen.json"
LOG = ROOT / "logs" / "calendar_changes.jsonl"

EVENTISH = re.compile(r"\b(appointment|appt|reservation|reserved|booking|booked|confirm(ed|ation)|your (visit|stay|trip|order is ready)|"
                      r"invit(e|ed|ation)|rsvp|tickets?|check[- ]?in|interview|scheduled|meeting|webinar|event|"
                      r"itinerary|flight|boarding|pick ?up|delivery window|class|session|game|concert|show)\b", re.I)


def _load(p: Path, default):
    try:
        return json.loads(p.read_text())
    except Exception:
        return default


def _save(p: Path, data) -> None:
    p.parent.mkdir(exist_ok=True)
    p.write_text(json.dumps(data, indent=1, default=str))


def _log(entry: dict) -> None:
    LOG.parent.mkdir(exist_ok=True)
    with open(LOG, "a") as f:
        f.write(json.dumps({"ts": time.strftime("%Y-%m-%d %H:%M:%S"), **entry}, default=str) + "\n")


def add(title: str, start: str, end: str | None = None, all_day: bool = False, location: str = "", notes: str = "",
        yearly: bool = False, alert_minutes: int | None = None, source: str = "__OWNER__ asked") -> dict:
    r = ical.add_event(title, start, end, all_day, location, notes, yearly, alert_minutes)
    _log({"action": "add", "title": title, "when": r["when"], "calendar": r["calendar"], "source": source})
    return r


def upcoming(days: int = 7) -> list[dict]:
    return ical.events(days)


def upcoming_birthdays(days: int = 14) -> list[dict]:
    return [e for e in ical.events(days) if re.search(r"birthday|b-?day", e["title"], re.I)]


def add_birthday(name: str, month: int, day: int, year: int | None = None) -> dict:
    """Yearly all-day event on his main calendar, with a 9am reminder the day before."""
    today = datetime.now(ical.TZ).date()
    y = today.year if (month, day) >= (today.month, today.day) else today.year + 1
    d = f"{y:04d}-{int(month):02d}-{int(day):02d}"
    return add(f"{name}'s Birthday", d, all_day=True, yearly=True,
               notes=(f"Born {year}" if year else ""), source="__OWNER__ asked (birthday)")


# ---- proposals from email ----------------------------------------------------

def pending() -> list[dict]:
    return [p for p in _load(PENDING, []) if p.get("status") == "pending"]


def decide(pid: str, approve: bool) -> dict:
    items = _load(PENDING, [])
    p = next((x for x in items if x.get("id") == pid), None)
    if not p or p.get("status") != "pending":
        return {"ok": False, "message": "That suggestion isn't waiting anymore."}
    if p.get("type") == "delete_calendar":
        if approve:
            try:
                r = ical.delete_calendar(p["calendar"])
            except Exception as e:
                return {"ok": False, "message": f"Couldn't delete it: {e}"}
            p.update(status="deleted", decided=time.strftime("%Y-%m-%d %H:%M"), backup=r["backup"])
            _log({"action": "delete_calendar", "calendar": p["calendar"], "events": r["events_backed_up"], "backup": r["backup"]})
            msg = (f"Deleted the '{p['calendar']}' calendar ({r['events_backed_up']} events). A backup copy was saved in "
                   "Jarvis/data/calendar_backups.")
        else:
            p.update(status="kept", decided=time.strftime("%Y-%m-%d %H:%M"))
            msg = f"Kept the '{p['calendar']}' calendar — nothing was deleted."
        _save(PENDING, items)
        return {"ok": True, "message": msg}
    if approve:
        try:
            r = add(p["title"], p["start"], p.get("end"), p.get("all_day", False), p.get("location", ""),
                    p.get("notes", ""), source=f"email: {p.get('subject', '')[:80]}")
        except Exception as e:
            return {"ok": False, "message": f"Couldn't add it: {e}"}
        p.update(status="added", decided=time.strftime("%Y-%m-%d %H:%M"))
        msg = f"Added to your calendar: {p['title']} — {r['when']}."
    else:
        p.update(status="skipped", decided=time.strftime("%Y-%m-%d %H:%M"))
        msg = f"Skipped: {p['title']}."
    _save(PENDING, items)
    try:
        from shared import decisions
        decisions.record("calendar", "approved" if approve else "skipped",
                         (f"Delete the '{p.get('calendar')}' calendar" if p.get("type") == "delete_calendar"
                          else f"Add to calendar from email: {p.get('title')} ({p.get('start')})"),
                         key=f"calendar|{(p.get('title') or '').lower()}|{str(p.get('start'))[:10]}")
    except Exception:
        pass
    return {"ok": True, "message": msg}


def _extract(m: dict, body: str) -> dict | None:
    from openai import OpenAI
    now = datetime.now(ical.TZ)
    prompt = (
        f"You read one email for __OWNER__ ({__import__('shared.kit', fromlist=['x']).personal('executive_assistant', 'home_area', '') or 'their area'}; {__import__('shared.kit', fromlist=['x']).timezone()} time). "
        "Decide if it contains a SPECIFIC, "
        "REAL event that HE is attending or that is booked for him: a flight he booked, an appointment, a reservation, "
        "an interview, an invitation addressed to him personally, tickets he bought, a scheduled delivery/pickup window, "
        "or a local event he'd plausibly attend that has an exact date. NOT events: marketing, sales, newsletters, "
        "webinars sent to a mailing list, deadlines, bills, shipping updates without a time window, anything without an exact date.\n"
        f"Today is {now:%A %Y-%m-%d}. Use the owner's local time. Return ONLY JSON: "
        '{"is_event": true/false, "title": "short calendar title", "start": "YYYY-MM-DD HH:MM or YYYY-MM-DD", '
        '"end": "same format or empty", "all_day": true/false, "location": "", "why": "one line: why this is his event"}\n\n'
        f"From: {m.get('sender')}\nSubject: {m.get('subject')}\n\n{body[:6000]}")
    r = OpenAI(timeout=60).chat.completions.create(model="gpt-4o-mini", temperature=0, response_format={"type": "json_object"},
                                                    messages=[{"role": "user", "content": prompt}])
    try:
        d = json.loads(r.choices[0].message.content)
    except Exception:
        return None
    if not d.get("is_event") or not d.get("title") or not re.match(r"\d{4}-\d{2}-\d{2}", str(d.get("start", ""))):
        return None
    try:
        day = datetime.strptime(d["start"][:10], "%Y-%m-%d").date()
    except ValueError:
        return None
    if day < now.date():
        return None   # already happened
    return d


def scan_emails(days: int = 2, max_reads: int = 12) -> dict:
    from shared import email_triage as et
    seen = set(_load(SEEN, []))
    msgs, errors = et.fetch_recent(days, 40)
    items = _load(PENDING, [])
    have = {(p["title"].lower(), p["start"][:10]) for p in items}
    try:
        existing = {(e["title"].lower(), e["date"]) for e in ical.events(120)}
    except Exception as e:
        existing = set()
        errors.append(f"calendar: {e}"[:200])
    added, reads = [], 0
    for m in msgs:
        key = f"{m['account']}:{m['id']}"
        if key in seen:
            continue
        c = et.classify(m)["category"]
        text = f"{m.get('subject', '')} {m.get('snippet', '')}"
        if c in ("promo", "social", "receipt", "bill") or not (c in ("flight", "event") or EVENTISH.search(text)):
            seen.add(key)
            continue
        if reads >= max_reads:
            break        # the rest are checked next time
        reads += 1
        seen.add(key)
        try:
            d = _extract(m, et._body(m))
        except Exception as e:
            errors.append(f"read {m.get('subject', '')[:40]}: {e}"[:200])
            continue
        if not d:
            continue
        k = (d["title"].lower(), d["start"][:10])
        if k in have or k in existing:
            continue
        try:
            from shared import decisions
            if decisions.was_rejected(f"calendar|{k[0]}|{k[1]}"):
                continue
        except Exception:
            pass
        have.add(k)
        p = {"id": uuid.uuid4().hex[:8], "status": "pending", "title": d["title"][:120], "start": d["start"],
             "end": d.get("end") or None, "all_day": bool(d.get("all_day")) or len(d["start"]) == 10,
             "location": (d.get("location") or "")[:150], "why": (d.get("why") or "")[:200],
             "from": m.get("sender", "")[:80], "subject": m.get("subject", "")[:120], "account": m["account"],
             "notes": f"From email: {m.get('subject', '')[:100]} ({m.get('sender', '')[:60]})", "found": time.strftime("%Y-%m-%d %H:%M")}
        items.append(p)
        added.append(p)
    # forget old suggestions (decided >30 days ago, or still pending after the event date)
    today = datetime.now(ical.TZ).date().isoformat()
    items = [p for p in items if not (p["status"] == "pending" and p.get("type") != "delete_calendar" and p["start"][:10] < today)][-300:]
    _save(PENDING, items)
    _save(SEEN, list(seen)[-3000:])
    return {"new_suggestions": [{k: p[k] for k in ("title", "start", "location", "why")} for p in added],
            "waiting_for_owner": len(pending()), "errors": errors}


def when_text(p: dict) -> str:
    if p.get("type") == "delete_calendar":
        return "waiting for your OK"
    try:
        if p.get("all_day") or len(p["start"]) == 10:
            return datetime.strptime(p["start"][:10], "%Y-%m-%d").strftime("%a %b %-d")
        return datetime.strptime(p["start"][:16], "%Y-%m-%d %H:%M").strftime("%a %b %-d, %-I:%M %p")
    except Exception:
        return p.get("start", "")


# ---- change / delete on __OWNER__'s request -------------------------------------
REFS = ROOT / "data" / "calendar_refs.json"


def find(query: str = "", days_back: int = 30, days_ahead: int = 365) -> list[dict]:
    """Search his calendars. Each result gets a short event_id for calendar_change / calendar_delete_event."""
    found = ical.find_events(query, days_back, days_ahead)
    refs = _load(REFS, {})
    out = []
    for e in found[:25]:
        eid = uuid.uuid5(uuid.NAMESPACE_URL, e["href"]).hex[:8]
        refs[eid] = {"href": e["href"], "etag": e["etag"], "title": e["title"]}
        out.append({"event_id": eid, **{k: e[k] for k in ("title", "when", "location", "calendar", "repeats")}})
    _save(REFS, dict(list(refs.items())[-500:]))
    return out


def _ref(eid: str) -> dict:
    r = _load(REFS, {}).get(eid)
    if not r:
        raise ical.CalendarError("Unknown event_id — search with calendar_find first.")
    return r


def change(eid: str, start: str | None = None, end: str | None = None, title: str | None = None,
           location: str | None = None) -> dict:
    r = _ref(eid)
    res = ical.change_event(r["href"], r["etag"], start, end, title, location)
    _log({"action": "change", "title": r["title"], "new_when": res["when"], "new_title": title, "backup": res["backup"]})
    return res


def delete_event(eid: str) -> dict:
    r = _ref(eid)
    res = ical.delete_event(r["href"], r["etag"])
    _log({"action": "delete_event", "title": res.get("title"), "when": res.get("when"), "backup": res["backup"]})
    return res


def request_delete_calendar(name: str) -> dict:
    """Whole calendars are only deleted after __OWNER__ taps Confirm on the dashboard."""
    info = ical.calendar_summary(name)
    if info["name"].lower() == ical.main_calendar()["name"].lower():
        raise ical.CalendarError("That's the main calendar Jarvis adds events to — it can't be deleted from here.")
    items = _load(PENDING, [])
    if any(p.get("type") == "delete_calendar" and p.get("status") == "pending" and p.get("calendar") == info["name"] for p in items):
        return {"waiting": True, "message": f"Deleting the '{info['name']}' calendar is already waiting for __OWNER__'s OK on the dashboard."}
    items.append({"id": uuid.uuid4().hex[:8], "type": "delete_calendar", "status": "pending", "calendar": info["name"],
                  "events": info["events"], "title": f"DELETE the whole '{info['name']}' calendar ({info['events']} events)",
                  "start": "9999-12-31", "found": time.strftime("%Y-%m-%d %H:%M")})
    _save(PENDING, items)
    return {"waiting_for_owner": True, "calendar": info["name"], "events": info["events"],
            "message": (f"__OWNER__ must confirm on the dashboard (Coordinator card) before the '{info['name']}' calendar "
                        f"and its {info['events']} events are deleted. A backup is saved first.")}

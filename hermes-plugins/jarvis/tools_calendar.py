"""Coordinator's Apple Calendar tools (__OWNER__'s main iCloud calendar — shows on his iPhone).
Adding is allowed when __OWNER__ asks. Events found in emails are only SUGGESTED on the dashboard;
he approves each one there. See shared/calendar_book.py."""
from __future__ import annotations

import json

SCHEMAS = {
    "calendar_upcoming": {"name": "calendar_upcoming",
        "description": "__OWNER__'s Apple Calendar events for the next N days (all his calendars), with times and places.",
        "parameters": {"type": "object", "properties": {"days": {"type": "integer", "description": "Default 7."}}}},
    "calendar_add": {"name": "calendar_add",
        "description": ("Add an event to __OWNER__'s main Apple Calendar (it appears on his iPhone). ONLY when __OWNER__ asked "
                        "for this event. start/end: 'YYYY-MM-DD HH:MM' (his local time) or 'YYYY-MM-DD' for all-day. If he "
                        "didn't give an end, leave it out (1 hour). Confirm back exactly what was added."),
        "parameters": {"type": "object", "properties": {
            "title": {"type": "string"}, "start": {"type": "string"}, "end": {"type": "string"},
            "all_day": {"type": "boolean"}, "location": {"type": "string"}, "notes": {"type": "string"},
            "alert_minutes": {"type": "integer", "description": "Reminder this many minutes before (default 30; all-day: 9am the day before)."}},
            "required": ["title", "start"]}},
    "calendar_add_birthday": {"name": "calendar_add_birthday",
        "description": "Put someone's birthday on __OWNER__'s calendar, repeating every year (only when he asks).",
        "parameters": {"type": "object", "properties": {
            "name": {"type": "string"}, "month": {"type": "integer"}, "day": {"type": "integer"},
            "year": {"type": "integer", "description": "Birth year, if he said it."}}, "required": ["name", "month", "day"]}},
    "calendar_birthdays": {"name": "calendar_birthdays",
        "description": "Birthdays coming up on __OWNER__'s calendar in the next N days.",
        "parameters": {"type": "object", "properties": {"days": {"type": "integer", "description": "Default 14."}}}},
    "calendar_suggestions": {"name": "calendar_suggestions",
        "description": ("Events found in __OWNER__'s emails that are waiting for his approval on the dashboard. Optionally "
                        "scan=true to check recent email for new ones now. You cannot approve them; he does."),
        "parameters": {"type": "object", "properties": {"scan": {"type": "boolean"}}}},
    "calendar_find": {"name": "calendar_find",
        "description": ("Search __OWNER__'s calendars by words in the title or place (e.g. 'garage sale'), from 30 days ago to a "
                        "year ahead. Returns event_id for each match — needed to change or delete it."),
        "parameters": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}},
    "calendar_change": {"name": "calendar_change",
        "description": ("Change an event __OWNER__ asked to change: new start ('YYYY-MM-DD HH:MM' local time, or 'YYYY-MM-DD' "
                        "for all-day), optional end (if left out, it keeps its length), new title or place. Use the event_id "
                        "from calendar_find. If several events match, ask him which one first."),
        "parameters": {"type": "object", "properties": {
            "event_id": {"type": "string"}, "start": {"type": "string"}, "end": {"type": "string"},
            "title": {"type": "string"}, "location": {"type": "string"}}, "required": ["event_id"]}},
    "calendar_delete_event": {"name": "calendar_delete_event",
        "description": ("Delete ONE event __OWNER__ explicitly asked to delete (event_id from calendar_find; a backup copy is "
                        "saved). If several events match his words, ask which one first. Never delete on your own."),
        "parameters": {"type": "object", "properties": {"event_id": {"type": "string"}}, "required": ["event_id"]}},
    "calendar_delete_calendar": {"name": "calendar_delete_calendar",
        "description": ("__OWNER__ asked to delete a WHOLE calendar (e.g. 'Old work'): this puts a Confirm button on his dashboard "
                        "showing how many events it has. Nothing is deleted until he taps Confirm there. Tell him that."),
        "parameters": {"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]}},
}


def _w(fn):
    def h(args: dict, **kwargs) -> str:
        try:
            return json.dumps(fn(args or {}), default=str)
        except Exception as e:
            return json.dumps({"error": f"{type(e).__name__}: {e}"[:400]})
    return h


def _cb():
    from shared import calendar_book
    return calendar_book


def _suggestions(a):
    cb = _cb()
    res = cb.scan_emails() if a.get("scan") else {}
    return {**res, "waiting": [{"title": p["title"], "when": cb.when_text(p), "location": p.get("location"),
                                "from_email": p.get("subject")} for p in cb.pending()],
            "note": "__OWNER__ approves these on the Coordinator card on the dashboard."}


HANDLERS = {
    "calendar_upcoming": _w(lambda a: {"events": _cb().upcoming(int(a.get("days") or 7))}),
    "calendar_add": _w(lambda a: _cb().add(a["title"], a["start"], a.get("end") or None, bool(a.get("all_day")),
                                            a.get("location") or "", a.get("notes") or "", False, a.get("alert_minutes"))),
    "calendar_add_birthday": _w(lambda a: _cb().add_birthday(a["name"], int(a["month"]), int(a["day"]), a.get("year"))),
    "calendar_birthdays": _w(lambda a: {"birthdays": _cb().upcoming_birthdays(int(a.get("days") or 14))}),
    "calendar_suggestions": _w(_suggestions),
    "calendar_find": _w(lambda a: {"matches": _cb().find(a.get("query") or "")}),
    "calendar_change": _w(lambda a: _cb().change(a["event_id"], a.get("start") or None, a.get("end") or None,
                                                  a.get("title") or None, a.get("location"))),
    "calendar_delete_event": _w(lambda a: _cb().delete_event(a["event_id"])),
    "calendar_delete_calendar": _w(lambda a: _cb().request_delete_calendar(a["name"])),
}

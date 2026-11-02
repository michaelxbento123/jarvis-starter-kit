"""Apple (iCloud) Calendar over CalDAV — the same protocol the iPhone uses, so anything added here
shows up on __OWNER__'s phone, iPad and Mac within a minute.

Signs in with the iCloud email + app-specific password already saved for his iCloud mail
(mailbox account "icloud"); Apple app-specific passwords work for Mail, Calendar and Contacts.
No extra packages: plain HTTP (httpx) + a small iCalendar reader/writer.
"""
from __future__ import annotations

import os
import re
import uuid
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import httpx

TZ = ZoneInfo(os.environ.get("JARVIS_TIMEZONE", "America/New_York"))
BASE = "https://caldav.icloud.com"
NS = {"d": "DAV:", "c": "urn:ietf:params:xml:ns:caldav", "cs": "http://calendarserver.org/ns/",
      "ic": "http://apple.com/ns/ical/"}


class CalendarError(Exception):
    pass


def _auth() -> tuple[str, str]:
    from shared import state_store
    accts = [a for a in state_store.list_mailbox_accounts() if a.provider == "icloud"]
    if not accts:
        raise CalendarError("No iCloud account is connected (Jarvis uses the iCloud mail sign-in for the calendar).")
    a = accts[0]
    return a.email_address, a.password


def _client() -> httpx.Client:
    return httpx.Client(auth=_auth(), timeout=30, follow_redirects=True,
                        headers={"User-Agent": "Jarvis/1.0 (CalDAV)"})


def _propfind(c: httpx.Client, url: str, body: str, depth: str = "0") -> ET.Element:
    r = c.request("PROPFIND", url, content=body.encode(), headers={"Depth": depth, "Content-Type": "application/xml; charset=utf-8"})
    if r.status_code == 401:
        raise CalendarError("Apple rejected the sign-in (the iCloud app-specific password may have been revoked).")
    if r.status_code not in (207, 200):
        raise CalendarError(f"Calendar server answered {r.status_code} for PROPFIND {url}")
    return ET.fromstring(r.content)


def _abs(base_url: str, href: str) -> str:
    if href.startswith("http"):
        return href
    m = re.match(r"(https?://[^/]+)", base_url)
    return m.group(1) + href


def calendars() -> list[dict]:
    """Every calendar on the account that holds events: name, url, color, whether it's writable."""
    with _client() as c:
        root = _propfind(c, BASE + "/", '<d:propfind xmlns:d="DAV:"><d:prop><d:current-user-principal/></d:prop></d:propfind>')
        href = root.find(".//d:current-user-principal/d:href", NS)
        if href is None:
            raise CalendarError("Couldn't find the iCloud calendar account.")
        principal = _abs(BASE, href.text.strip())
        root = _propfind(c, principal, '<d:propfind xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav">'
                                       '<d:prop><c:calendar-home-set/></d:prop></d:propfind>')
        home = root.find(".//c:calendar-home-set/d:href", NS)
        if home is None:
            raise CalendarError("Couldn't find the calendar list.")
        home_url = _abs(principal, home.text.strip())
        root = _propfind(c, home_url, '<d:propfind xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav" '
                                      'xmlns:ic="http://apple.com/ns/ical/"><d:prop><d:displayname/><d:resourcetype/>'
                                      '<c:supported-calendar-component-set/><ic:calendar-color/><d:current-user-privilege-set/>'
                                      '</d:prop></d:propfind>', depth="1")
    out = []
    for resp in root.findall("d:response", NS):
        if resp.find(".//d:resourcetype/c:calendar", NS) is None:
            continue
        comps = [x.get("name") for x in resp.findall(".//c:supported-calendar-component-set/c:comp", NS)]
        if comps and "VEVENT" not in comps:
            continue          # Reminders lists, not calendars
        name = (resp.findtext(".//d:displayname", default="", namespaces=NS) or "").strip()
        privs = [p.tag.split("}")[-1] for p in resp.findall(".//d:current-user-privilege-set/d:privilege/*", NS)]
        out.append({"name": name or "(no name)", "url": _abs(home_url, resp.findtext("d:href", namespaces=NS).strip()),
                    "writable": (not privs) or any(p in ("write", "write-content", "all", "bind") for p in privs)})
    return out


def main_calendar() -> dict:
    """__OWNER__'s main calendar: JARVIS_CALENDAR in .env if set, else 'Home', else 'Calendar', else the first writable one."""
    cals = [c for c in calendars() if c["writable"]]
    if not cals:
        raise CalendarError("No writable calendar found on the iCloud account.")
    want = os.environ.get("JARVIS_CALENDAR", "").strip().lower()
    for name in ([want] if want else []) + ["home", "calendar", "personal"]:
        for c in cals:
            if c["name"].lower() == name:
                return c
    return cals[0]


# ---- iCalendar reading --------------------------------------------------------

def _unfold(ics: str) -> list[str]:
    return re.sub(r"\r?\n[ \t]", "", ics).splitlines()


def _parse_dt(value: str, params: str) -> tuple[datetime | date, bool]:
    value = value.strip()
    if "VALUE=DATE" in params.upper() or re.fullmatch(r"\d{8}", value):
        return datetime.strptime(value[:8], "%Y%m%d").date(), True
    tz = TZ
    m = re.search(r"TZID=([^;:]+)", params)
    if m:
        try:
            tz = ZoneInfo(m.group(1).strip('"'))
        except Exception:
            tz = TZ
    if value.endswith("Z"):
        return datetime.strptime(value, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc).astimezone(TZ), False
    return datetime.strptime(value[:15], "%Y%m%dT%H%M%S").replace(tzinfo=tz).astimezone(TZ), False


def _unescape(s: str) -> str:
    return s.replace("\\n", "\n").replace("\\N", "\n").replace("\\,", ",").replace("\\;", ";").replace("\\\\", "\\")


def parse_events(ics: str) -> list[dict]:
    events, cur = [], None
    for line in _unfold(ics):
        if line == "BEGIN:VEVENT":
            cur = {}
        elif line == "END:VEVENT" and cur is not None:
            if cur.get("start"):
                events.append(cur)
            cur = None
        elif cur is not None and ":" in line:
            head, val = line.split(":", 1)
            name, _, params = head.partition(";")
            if name == "SUMMARY":
                cur["title"] = _unescape(val)
            elif name == "LOCATION":
                cur["location"] = _unescape(val)
            elif name == "DESCRIPTION":
                cur["notes"] = _unescape(val)[:300]
            elif name == "UID":
                cur["uid"] = val
            elif name == "RRULE":
                cur["repeats"] = val
            elif name in ("DTSTART", "DTEND"):
                try:
                    dt, allday = _parse_dt(val, params)
                except ValueError:
                    continue
                cur["start" if name == "DTSTART" else "end"] = dt
                if name == "DTSTART":
                    cur["all_day"] = allday
            elif name == "RECURRENCE-ID":
                cur["recurrence_id"] = val
    return events


def events(days: int = 7, start: datetime | None = None, calendar_names: list[str] | None = None) -> list[dict]:
    """Events from now (or start) through the next N days on every calendar (repeating events expanded)."""
    start = (start or datetime.now(TZ)).astimezone(timezone.utc)
    end = start + timedelta(days=days)
    s, e = start.strftime("%Y%m%dT%H%M%SZ"), end.strftime("%Y%m%dT%H%M%SZ")
    body = ('<c:calendar-query xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav"><d:prop><d:getetag/>'
            f'<c:calendar-data><c:expand start="{s}" end="{e}"/></c:calendar-data></d:prop>'
            '<c:filter><c:comp-filter name="VCALENDAR"><c:comp-filter name="VEVENT">'
            f'<c:time-range start="{s}" end="{e}"/></c:comp-filter></c:comp-filter></c:filter></c:calendar-query>')
    out = []
    cals = calendars()
    with _client() as c:
        for cal in cals:
            if calendar_names and cal["name"] not in calendar_names:
                continue
            r = c.request("REPORT", cal["url"], content=body.encode(),
                          headers={"Depth": "1", "Content-Type": "application/xml; charset=utf-8"})
            if r.status_code not in (207, 200):
                continue
            root = ET.fromstring(r.content)
            for data in root.iter("{urn:ietf:params:xml:ns:caldav}calendar-data"):
                for ev in parse_events(data.text or ""):
                    ev["calendar"] = cal["name"]
                    out.append(ev)

    def key(ev):
        st = ev["start"]
        return st if isinstance(st, datetime) else datetime(st.year, st.month, st.day, tzinfo=TZ)
    out.sort(key=key)
    return [_display(ev) for ev in out]


def _display(ev: dict) -> dict:
    st, en = ev.get("start"), ev.get("end")
    if ev.get("all_day"):
        when = st.strftime("%a %b %-d") + " (all day)"
    else:
        when = st.strftime("%a %b %-d, %-I:%M %p") + (f" – {en.strftime('%-I:%M %p')}" if isinstance(en, datetime) else "")
    return {"title": ev.get("title", "(no title)"), "when": when, "date": (st.date() if isinstance(st, datetime) else st).isoformat(),
            "start": st.isoformat(), "all_day": bool(ev.get("all_day")), "location": ev.get("location", ""),
            "calendar": ev.get("calendar", ""), "repeats": ev.get("repeats", ""), "uid": ev.get("uid", "")}


# ---- iCalendar writing --------------------------------------------------------

def _escape(s: str) -> str:
    return (s or "").replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def _fold(line: str) -> str:
    out, b = [], line.encode()
    while len(b) > 74:
        cut = 74
        while cut > 0 and (b[cut] & 0xC0) == 0x80:
            cut -= 1
        out.append(b[:cut].decode())
        b = b[cut:]
    out.append(b.decode())
    return "\r\n ".join(out)


def add_event(title: str, start: str, end: str | None = None, all_day: bool = False, location: str = "",
              notes: str = "", yearly: bool = False, alert_minutes: int | None = None, calendar: str | None = None) -> dict:
    """start/end: 'YYYY-MM-DD' (all day) or 'YYYY-MM-DD HH:MM' in __OWNER__'s time zone.
    yearly=True repeats every year (birthdays). alert_minutes: reminder before (default 30 min; all-day: 9am day before)."""
    if not title.strip():
        raise CalendarError("The event needs a title.")
    try:
        if all_day or re.fullmatch(r"\d{4}-\d{2}-\d{2}", start.strip()):
            all_day = True
            d0 = datetime.strptime(start.strip()[:10], "%Y-%m-%d").date()
            d1 = datetime.strptime(end.strip()[:10], "%Y-%m-%d").date() + timedelta(days=1) if end else d0 + timedelta(days=1)
            dt_lines = [f"DTSTART;VALUE=DATE:{d0:%Y%m%d}", f"DTEND;VALUE=DATE:{d1:%Y%m%d}"]
            shown = d0.strftime("%a %b %-d") + " (all day)"
        else:
            s = datetime.strptime(start.strip()[:16].replace("T", " "), "%Y-%m-%d %H:%M").replace(tzinfo=TZ)
            e = (datetime.strptime(end.strip()[:16].replace("T", " "), "%Y-%m-%d %H:%M").replace(tzinfo=TZ)
                 if end else s + timedelta(hours=1))
            if e <= s:
                raise CalendarError("The end time is before the start time.")
            dt_lines = [f"DTSTART:{s.astimezone(timezone.utc):%Y%m%dT%H%M%SZ}", f"DTEND:{e.astimezone(timezone.utc):%Y%m%dT%H%M%SZ}"]
            shown = s.strftime("%a %b %-d, %-I:%M %p") + " – " + e.strftime("%-I:%M %p")
    except ValueError:
        raise CalendarError("Dates must look like 2026-10-20 or 2026-10-20 14:30.")
    uid = f"{uuid.uuid4()}@jarvis"
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Jarvis//EN", "CALSCALE:GREGORIAN", "BEGIN:VEVENT",
             f"UID:{uid}", f"DTSTAMP:{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}", *dt_lines, f"SUMMARY:{_escape(title)}"]
    if location:
        lines.append(f"LOCATION:{_escape(location)}")
    if notes:
        lines.append(f"DESCRIPTION:{_escape(notes)}")
    if yearly:
        lines.append("RRULE:FREQ=YEARLY")
    trig = (f"-PT{int(alert_minutes)}M" if alert_minutes is not None else ("-PT15H" if all_day else "-PT30M"))
    lines += ["BEGIN:VALARM", "ACTION:DISPLAY", f"DESCRIPTION:{_escape(title)}", f"TRIGGER:{trig}", "END:VALARM",
              "END:VEVENT", "END:VCALENDAR"]
    ics = "\r\n".join(_fold(l) for l in lines) + "\r\n"
    cal = None
    if calendar:
        cal = next((c for c in calendars() if c["name"].lower() == calendar.lower() and c["writable"]), None)
    cal = cal or main_calendar()
    url = cal["url"].rstrip("/") + "/" + uid.replace("@", "-") + ".ics"
    with _client() as c:
        r = c.put(url, content=ics.encode(), headers={"Content-Type": "text/calendar; charset=utf-8", "If-None-Match": "*"})
    if r.status_code not in (200, 201, 204):
        raise CalendarError(f"Apple Calendar refused the event ({r.status_code}): {r.text[:200]}")
    return {"added": True, "title": title, "when": shown, "calendar": cal["name"], "repeats_yearly": yearly,
            "location": location, "uid": uid}


# ---- find / change / delete (__OWNER__ asks; backups kept) ---------------------

BACKUPS = __import__("pathlib").Path(__file__).resolve().parents[2] / "data" / "calendar_backups"


def _report(c: httpx.Client, url: str, s: str | None, e: str | None) -> list[tuple[str, str, str]]:
    """(href, etag, raw ics) for every event resource on a calendar (in the time range if given)."""
    rng = f'<c:time-range start="{s}" end="{e}"/>' if s else ""
    body = ('<c:calendar-query xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav"><d:prop><d:getetag/><c:calendar-data/>'
            '</d:prop><c:filter><c:comp-filter name="VCALENDAR"><c:comp-filter name="VEVENT">' + rng +
            '</c:comp-filter></c:comp-filter></c:filter></c:calendar-query>')
    r = c.request("REPORT", url, content=body.encode(), headers={"Depth": "1", "Content-Type": "application/xml; charset=utf-8"})
    if r.status_code not in (207, 200):
        raise CalendarError(f"Calendar server answered {r.status_code} reading {url}")
    out = []
    for resp in ET.fromstring(r.content).findall("d:response", NS):
        href = (resp.findtext("d:href", namespaces=NS) or "").strip()
        etag = (resp.findtext(".//d:getetag", namespaces=NS) or "").strip()
        data = resp.findtext(".//c:calendar-data", namespaces=NS) or ""
        if href and data:
            out.append((_abs(url, href), etag, data))
    return out


def find_events(query: str = "", days_back: int = 30, days_ahead: int = 365, calendar: str | None = None) -> list[dict]:
    """Events whose title/location contains the words in `query` (or all, if empty), with the resource
    reference needed to change or delete them."""
    now = datetime.now(timezone.utc)
    s = (now - timedelta(days=days_back)).strftime("%Y%m%dT%H%M%SZ")
    e = (now + timedelta(days=days_ahead)).strftime("%Y%m%dT%H%M%SZ")
    words = [w for w in re.findall(r"\w+", (query or "").lower()) if len(w) > 1]
    out = []
    with _client() as c:
        for cal in calendars():
            if calendar and cal["name"].lower() != calendar.lower():
                continue
            for href, etag, raw in _report(c, cal["url"], s, e):
                for ev in parse_events(raw)[:1]:        # the master event of this resource
                    hay = f"{ev.get('title', '')} {ev.get('location', '')}".lower()
                    if words and not all(w in hay for w in words):
                        continue
                    d = _display({**ev, "calendar": cal["name"]})
                    d.update(href=href, etag=etag)
                    out.append(d)
    out.sort(key=lambda d: d["start"])
    return out


def _backup(name: str, ics_parts: list[str]) -> str:
    BACKUPS.mkdir(parents=True, exist_ok=True)
    p = BACKUPS / f"{time_stamp()}-{re.sub(r'[^A-Za-z0-9]+', '_', name)[:40]}.ics"
    events_txt = []
    for raw in ics_parts:
        m = re.search(r"BEGIN:VEVENT.*?END:VEVENT", raw.replace("\r\n", "\n"), re.S)
        if m:
            events_txt.append(m.group(0))
    p.write_text("BEGIN:VCALENDAR\nVERSION:2.0\nPRODID:-//Jarvis backup//EN\n" + "\n".join(events_txt) + "\nEND:VCALENDAR\n")
    return str(p)


def time_stamp() -> str:
    return datetime.now(TZ).strftime("%Y%m%d-%H%M%S")


def _ics_dt_lines(start: str, end: str | None, keep_minutes: int | None) -> tuple[list[str], str, bool]:
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", start.strip()):
        d0 = datetime.strptime(start.strip(), "%Y-%m-%d").date()
        d1 = datetime.strptime(end.strip()[:10], "%Y-%m-%d").date() + timedelta(days=1) if end else d0 + timedelta(days=1)
        return [f"DTSTART;VALUE=DATE:{d0:%Y%m%d}", f"DTEND;VALUE=DATE:{d1:%Y%m%d}"], d0.strftime("%a %b %-d") + " (all day)", True
    s = datetime.strptime(start.strip()[:16].replace("T", " "), "%Y-%m-%d %H:%M").replace(tzinfo=TZ)
    e = (datetime.strptime(end.strip()[:16].replace("T", " "), "%Y-%m-%d %H:%M").replace(tzinfo=TZ) if end
         else s + timedelta(minutes=keep_minutes or 60))
    if e <= s:
        raise CalendarError("The end time is before the start time.")
    return ([f"DTSTART:{s.astimezone(timezone.utc):%Y%m%dT%H%M%SZ}", f"DTEND:{e.astimezone(timezone.utc):%Y%m%dT%H%M%SZ}"],
            s.strftime("%a %b %-d, %-I:%M %p") + " – " + e.strftime("%-I:%M %p"), False)


def change_event(href: str, etag: str, start: str | None = None, end: str | None = None, title: str | None = None,
                 location: str | None = None) -> dict:
    """Change an existing event's time (keeps its length if only a new start is given), title or place.
    The original is saved to data/calendar_backups first."""
    with _client() as c:
        r = c.get(href)
        if r.status_code != 200:
            raise CalendarError(f"Couldn't open that event ({r.status_code}).")
        raw, etag = r.text, r.headers.get("ETag", etag)
    backup = _backup("changed", [raw])
    lines = _unfold(raw)
    try:
        i0 = lines.index("BEGIN:VEVENT")
        i1 = lines.index("END:VEVENT", i0)
    except ValueError:
        raise CalendarError("That event couldn't be read.")
    ev = parse_events(raw)[0]
    shown = _display(ev)["when"]
    body = lines[i0 + 1:i1]
    if start:
        dur = None
        if isinstance(ev.get("start"), datetime) and isinstance(ev.get("end"), datetime):
            dur = int((ev["end"] - ev["start"]).total_seconds() // 60)
        new_dt, shown, _ = _ics_dt_lines(start, end, dur)
        body = [l for l in body if not re.match(r"(DTSTART|DTEND|DURATION)[;:]", l)]
        body = new_dt + body
    if title:
        body = [l for l in body if not l.startswith("SUMMARY")] + [f"SUMMARY:{_escape(title)}"]
    if location is not None:
        body = [l for l in body if not l.startswith("LOCATION")] + ([f"LOCATION:{_escape(location)}"] if location else [])
    body = [l for l in body if not re.match(r"(DTSTAMP|SEQUENCE|LAST-MODIFIED)[;:]", l)]
    seq = int((re.search(r"\nSEQUENCE:(\d+)", "\n" + "\n".join(lines[i0:i1])) or [0, 0])[1]) + 1
    body += [f"DTSTAMP:{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}", f"LAST-MODIFIED:{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}", f"SEQUENCE:{seq}"]
    new = lines[:i0 + 1] + body + lines[i1:]
    ics = "\r\n".join(_fold(l) for l in new) + "\r\n"
    with _client() as c:
        r = c.put(href, content=ics.encode(), headers={"Content-Type": "text/calendar; charset=utf-8", **({"If-Match": etag} if etag else {})})
    if r.status_code not in (200, 201, 204):
        raise CalendarError(f"Apple Calendar refused the change ({r.status_code}). Nothing was changed.")
    return {"changed": True, "title": title or ev.get("title"), "when": shown, "backup": backup,
            "repeats_note": "This was a repeating event — the whole series moved." if ev.get("repeats") else ""}


def delete_event(href: str, etag: str = "") -> dict:
    with _client() as c:
        r = c.get(href)
        if r.status_code != 200:
            raise CalendarError(f"Couldn't open that event ({r.status_code}).")
        ev = (parse_events(r.text) or [{}])[0]
        backup = _backup("deleted-" + str(ev.get("title", "event")), [r.text])
        r = c.request("DELETE", href, headers={"If-Match": r.headers.get("ETag", etag)} if (r.headers.get("ETag") or etag) else {})
    if r.status_code not in (200, 204):
        raise CalendarError(f"Apple Calendar refused the delete ({r.status_code}). Nothing was deleted.")
    return {"deleted": True, "title": ev.get("title"), "when": _display(ev)["when"] if ev.get("start") else "", "backup": backup}


def calendar_summary(name: str) -> dict:
    cal = next((c for c in calendars() if c["name"].lower() == name.strip().lower()), None)
    if not cal:
        raise CalendarError(f"No calendar named '{name}'. Calendars: " + ", ".join(c["name"] for c in calendars()))
    with _client() as c:
        items = _report(c, cal["url"], None, None)
    return {"name": cal["name"], "url": cal["url"], "events": len(items)}


def delete_calendar(name: str) -> dict:
    """Deletes a whole calendar. Called ONLY after __OWNER__ confirms on the dashboard. All its events are
    saved to data/calendar_backups first (and iCloud.com > Data Recovery can restore calendars too)."""
    if name.strip().lower() == main_calendar()["name"].lower():
        raise CalendarError("That's the main calendar Jarvis adds events to — not deleting it.")
    cal = next((c for c in calendars() if c["name"].lower() == name.strip().lower()), None)
    if not cal:
        raise CalendarError(f"No calendar named '{name}'.")
    with _client() as c:
        items = _report(c, cal["url"], None, None)
        backup = _backup("calendar-" + cal["name"], [raw for _, _, raw in items])
        r = c.request("DELETE", cal["url"])
    if r.status_code not in (200, 204):
        raise CalendarError(f"Apple refused to delete the calendar ({r.status_code}). Nothing was deleted.")
    return {"deleted_calendar": cal["name"], "events_backed_up": len(items), "backup": backup}

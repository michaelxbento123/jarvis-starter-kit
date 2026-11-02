#!/usr/bin/env python3
"""Read-only check of Jarvis's Apple Calendar connection. Adds nothing, changes nothing.
Run:  cd <your Jarvis folder> && .venv/bin/python3 scripts/test_calendar.py"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from dotenv import load_dotenv  # noqa: E402

load_dotenv()
from shared.clients import icloud_calendar as ic  # noqa: E402

try:
    cals = ic.calendars()
    print("Calendars found:", ", ".join(f"{c['name']}{'' if c['writable'] else ' (read-only)'}" for c in cals))
    print("Jarvis will add events to:", ic.main_calendar()["name"])
    evs = ic.events(7)
    print(f"Events in the next 7 days: {len(evs)}")
    for e in evs[:8]:
        print("  -", e["when"], "|", e["title"], f"[{e['calendar']}]")
    print("RESULT: OK")
except Exception as e:
    print("RESULT: PROBLEM —", type(e).__name__, e)

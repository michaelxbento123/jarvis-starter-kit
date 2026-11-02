"""Urgent-email alerts + hourly inbox tidying (the Executive Assistant's
background half). __OWNER__ asked for a morning briefing PLUS a heads-up during
the day when something urgent arrives (2026-10-14).

Every 10 minutes: look at new unread mail in every connected inbox and speak
up (voice + on screen) ONLY for
  - a message from one of his priority people,
  - a flight update for his own flights (delay, cancellation, gate/schedule change, check-in),
  - a bill due within 3 days (with the amount),
  - a real next step on a job (interview, offer, assessment, scheduling) — not confirmations or rejections,
  - something urgent about your website (no spoken alert for ordinary sales).
Oct 24 (__OWNER__): never speaks during the owner's quiet hours (setup); what arrives then waits until they end. On the very first run it only takes note of what's already in
the inbox, so turning this on doesn't trigger a flood of old alerts.
Every hour: tidy (label + archive promotions; never deletes).
Turn off with JARVIS_EMAIL_ALERTS=false.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import time

from shared import email_triage as et
from shared import state_store
from shared.clients import tts
from bridge.jarvis_bridge import ws

logger = logging.getLogger("jarvis_bridge.email_watch")
STATE = et.ROOT / "logs" / "email_alerted.json"
INTERVAL = 600
TIDY_EVERY = 3600
MAX_PER_CYCLE = 3


def _quiet_now() -> bool:
    """Never interrupt during the owner's quiet hours (setup; default 10pm to 9am) in their time zone."""
    from shared import kit
    start, end = kit.quiet_hours()
    try:
        from datetime import datetime
        from zoneinfo import ZoneInfo
        h = datetime.now(ZoneInfo(kit.timezone())).hour
    except Exception:
        h = time.localtime().tm_hour
    return (h >= start or h < end) if start > end else (start <= h < end)


def _load() -> dict:
    try:
        return json.loads(STATE.read_text())
    except Exception:
        return {}


def _save(s: dict) -> None:
    STATE.parent.mkdir(exist_ok=True)
    s["seen"] = s.get("seen", [])[-1000:]
    STATE.write_text(json.dumps(s))


def _name(sender: str) -> str:
    m = re.match(r'\s*"?([^"<]+?)"?\s*<', sender or "")
    return (m.group(1) if m else (sender or "someone")).strip()


def _find_alerts():
    state = _load()
    first_run = "seen" not in state
    seen = set(state.get("seen", []))
    msgs, _ = et.fetch_recent(days=1, limit_per_account=25)
    alerts, new_ids = [], []
    for m in msgs:
        key = f"{m['account']}:{m['id']}"
        if key in seen or not m.get("unread"):
            continue
        new_ids.append(key)
        if first_run:
            continue
        c = et.classify(m)
        if c["category"] == "person":
            alerts.append(f"New email from {_name(m['sender'])}: {m['subject']}.")
        elif c["category"] == "flight" and c["urgent"]:
            alerts.append(f"An update about your flight: {m['subject']}.")
        # Oct 24 (__OWNER__): no spoken interruptions for "thank you for applying" confirmations, rejections or other
        # unimportant mail — only a real next step (interview, offer, assessment, "schedule a call"). Everything still
        # shows on the Coordinator's card.
        elif c["category"] == "job" and c["urgent"]:
            alerts.append(f"A company wants to take a next step on a job — {_name(m['sender'])}: {m['subject']}.")
        elif c["category"] == "website" and c["urgent"]:
            alerts.append(f"Something needs attention on your website: {m['subject']}.")
        elif c["category"] == "bill":
            try:
                d = et.bill_details(et._body(m))
            except Exception:
                d = {}
            if et.due_soon(d.get("due")):
                alerts.append(f"A bill from {_name(m['sender'])} for {d.get('amount')} is due {d.get('due')}.")
    return alerts, new_ids, first_run, state


async def _announce(alerts: list[str]) -> None:
    if not alerts:
        return
    shown = alerts[:MAX_PER_CYCLE]
    text = "Pardon the interruption, sir. " + " ".join(shown)
    if len(alerts) > MAX_PER_CYCLE:
        text += f" And {len(alerts) - MAX_PER_CYCLE} more that need your attention."
    for _ in range(12):  # don't talk over an active conversation; wait up to 2 minutes
        mode, _resp = state_store.get_mode_and_response()
        if mode == "idle":
            break
        await asyncio.sleep(10)
    await ws.broadcast_response_final(text)
    await ws.broadcast_mode("speaking")
    try:
        await tts.speak(text)
    finally:
        await ws.broadcast_mode("idle")


async def run_forever() -> None:
    if os.environ.get("JARVIS_EMAIL_ALERTS", "true").lower() == "false":
        return
    await asyncio.sleep(90)  # let startup settle
    last_tidy = 0.0
    while True:
        try:
            from shared import agenda as _ag
            skipped = _ag.is_skipped("email")     # __OWNER__ skipped email alerts + tidy for today on the team calendar
        except Exception:
            skipped = False
        if skipped:
            await asyncio.sleep(INTERVAL)
            continue
        from shared import kit as _kit
        try:
            if _kit.on("executive_assistant", "urgent_email_alerts") and not _quiet_now():
                alerts, new_ids, first_run, state = await asyncio.to_thread(_find_alerts)
                await _announce(alerts)
                state["seen"] = state.get("seen", []) + new_ids
                _save(state)
                if first_run:
                    logger.info("email watch: noted %d existing emails; alerting on new ones from now", len(new_ids))
        except Exception:
            logger.exception("email watch tick failed")
        if _kit.on("executive_assistant", "inbox_tidy") and time.time() - last_tidy > TIDY_EVERY:
            try:
                r = await asyncio.to_thread(et.tidy, 1)
                last_tidy = time.time()
                if r.get("archived") or r.get("labeled"):
                    logger.info("inbox tidy: archived %s, labeled %s", r.get("archived"), r.get("labeled"))
            except Exception:
                logger.exception("inbox tidy failed")
        await asyncio.sleep(INTERVAL)

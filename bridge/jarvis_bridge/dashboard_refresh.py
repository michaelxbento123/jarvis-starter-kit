"""Keeps the dashboard panels current without waiting for the user to ask.

Reported live: "the dashboard with all the information isn't updating in
real time." Root cause — every panel (inbox, ads, website) only ever
updated as a side effect of a Hermes tool call during an active voice/text
turn (see voice_turn.py's tool.completed handler). Leave Jarvis sitting
idle and nothing re-fetches Gmail, ad spend, or site traffic no matter how
much time passes or how much actually changed upstream; the "live"
dashboard was actually only ever as fresh as the last thing you happened
to ask about.

This polls the same underlying data sources the Hermes tools use and
pushes a state broadcast on a fixed interval, independent of any
conversation. It calls shared/clients/* directly rather than the
hermes-plugins/jarvis tool handlers — those live in a directory Hermes
loads specially (hermes-plugins isn't even a valid Python module name,
hyphens aren't allowed), not something the bridge process can import
normally.

Real estate deals are deliberately not included: there's no live external
feed behind that panel yet (verified live — real_estate_source_deals
returns "No live data feed wired up for <county>" for every configured
county), so periodically "refreshing" it would just be a no-op poll
against nothing. Worth adding here once that's wired up for real.

Also regenerates the "Status Overview" stat-grid insight every cycle
(shared/status_overview.py) — reported live as showing a stale unread
count (95) 62+ hours after the real inbox had long since changed, since
that tile is a one-time LLM-triggered snapshot (render_view/
show_status_overview), not backed by live state the way Inbox/Ads/Website
are. Free to regenerate on every tick since it's pure aggregation of
state already being kept fresh here, not a fresh external fetch or an
LLM call.
"""
from __future__ import annotations

import asyncio
import logging
import os
import time

from shared import state_store, status_overview
from shared.clients import NotConfigured, ga4, gmail, google_ads, mailbox, site_orders
from shared import email_triage as _et


def _importance(sender: str, subject: str, snippet: str, account: str = "", labels=None) -> tuple[bool, str | None]:
    """Priority = __OWNER__'s 7 types (events, bills, people, social, jobs, website, real people)."""
    try:
        c = _et.classify({"account": account, "sender": sender, "subject": subject, "snippet": snippet,
                          "labels": labels or [], "list_unsubscribe": False})
    except Exception:
        return False, None
    msg = {"subject": subject, "snippet": snippet}
    if c["category"] == "social" and _et.is_priority(c, msg):
        return True, "the social page — needs your attention (account, payment or brand deal)"
    return _et.is_priority(c, msg), c["why"] or None
from shared.models import AdsAccountMetrics, InboxMessage, WebsiteStats
from bridge.jarvis_bridge import ws

logger = logging.getLogger("jarvis_bridge.dashboard_refresh")

# Deliberately longer than the social-post scheduler's 30s poll — this
# hits real external APIs (Gmail, Google Ads, GA4) with rate limits and
# quotas, not a local DB check, so a tight poll would burn quota for
# staleness nobody can perceive between polls anyway.
POLL_INTERVAL_SECONDS = int(os.environ.get("JARVIS_DASHBOARD_REFRESH_SECONDS", 180))

_CUSTOMER_IDS = {
    "main": os.environ.get("GOOGLE_ADS_CUSTOMER_ID_MAIN"),
    "brand": os.environ.get("GOOGLE_ADS_CUSTOMER_ID_BRAND"),
}


async def run_forever() -> None:
    # Reported live: this loop went completely silent for ~3 weeks on a
    # bridge process that otherwise stayed up and kept serving voice turns
    # fine — every panel was quietly stuck on 21-day-old data with zero
    # trace in the logs. A fresh restart of the exact same code reproduced
    # and logged the underlying failure (expired Gmail OAuth tokens)
    # instantly, so the exception handling itself was never the problem —
    # the task itself silently died at some point without either the
    # inner (_refresh_gmail etc.) or outer `except Exception` here ever
    # firing, meaning whatever killed it wasn't a plain Exception.
    # `except BaseException` (deliberately excluding CancelledError, which
    # must keep propagating so app.py's shutdown-time
    # `dashboard_refresh_task.cancel()` still actually stops this loop)
    # is a strictly wider net than before, and the per-tick heartbeat
    # below means a silently-dead loop now shows up as "logs just stopped
    # updating" instead of "nothing to grep for at all."
    tick = 0
    while True:
        tick += 1
        try:
            await _refresh_all()
            logger.info("dashboard refresh: tick %d complete", tick)
        except asyncio.CancelledError:
            raise
        except BaseException:
            logger.exception("dashboard refresh: tick %d failed", tick)
        await asyncio.sleep(POLL_INTERVAL_SECONDS)


async def _refresh_all() -> None:
    await asyncio.to_thread(_refresh_gmail)
    await asyncio.to_thread(_refresh_mailbox)
    await asyncio.to_thread(_refresh_ads)
    await asyncio.to_thread(_refresh_website)
    # Cheap local aggregation of state already refreshed above (not a
    # fresh external fetch or an LLM call), so always rebuilt and
    # broadcast rather than gated on whether any one source changed.
    await asyncio.to_thread(status_overview.build_and_store)
    await ws.broadcast_full_snapshot()


_COUNTS: dict = {}


def _save_counts() -> None:
    import json
    from pathlib import Path
    try:
        p = Path(__file__).resolve().parents[2] / "data" / "inbox_counts.json"
        p.parent.mkdir(exist_ok=True)
        p.write_text(json.dumps({"updated": time.strftime("%Y-%m-%d %H:%M"), "accounts": _COUNTS}, indent=1))
    except Exception:
        logger.exception("couldn't save inbox counts")


def _refresh_gmail() -> bool:
    """Mirror each Gmail INBOX's current unread mail (not all unread mail anywhere), and
    drop anything that has since been read, archived or deleted."""
    accounts = gmail.list_accounts()
    if not accounts:
        return False
    any_ok = False
    for account in accounts:
        try:
            messages = gmail.list_important(account.account_id, query="in:inbox is:unread", max_results=25)
            counts = gmail.inbox_counts(account.account_id)
        except Exception:
            logger.exception("dashboard refresh: gmail account %s failed", account.account_id)
            continue
        keep = set()
        for m in messages:
            mid = f"{account.account_id}:{m['id']}"
            keep.add(mid)
            important, reason = _importance(m["sender"], m["subject"], m["snippet"], account.account_id)
            state_store.upsert_inbox_message(InboxMessage(
                id=mid, account_id=account.account_id,
                sender=m["sender"], subject=m["subject"], snippet=m["snippet"],
                received_at=time.time(), important=important, flag_reason=reason,
                thread_id=m["thread_id"],
            ))
        state_store.prune_inbox(account.account_id, keep)
        _COUNTS[account.email_address] = counts
        any_ok = True
    _save_counts()
    return any_ok


def _refresh_mailbox() -> bool:
    accounts = mailbox.list_accounts()
    if not accounts:
        return False
    any_ok = False
    for account in accounts:
        try:
            messages = mailbox.list_important(account.account_id, unseen_only=True, max_results=25)
            unseen = mailbox.unseen_count(account.account_id)
        except Exception:
            logger.exception("dashboard refresh: mailbox account %s failed", account.account_id)
            continue
        keep = {f"{account.account_id}:{m['id']}" for m in messages}
        state_store.prune_inbox(account.account_id, keep)
        _COUNTS[getattr(account, "email_address", account.account_id)] = {"inbox_unread": unseen}
        for m in messages:
            important, reason = _importance(m["sender"], m["subject"], m["snippet"], account.account_id)
            state_store.upsert_inbox_message(InboxMessage(
                id=f"{account.account_id}:{m['id']}",
                account_id=account.account_id,
                sender=m["sender"], subject=m["subject"], snippet=m["snippet"],
                received_at=time.time(), important=important, flag_reason=reason,
                thread_id=m["thread_id"],
            ))
        any_ok = True
    _save_counts()
    return any_ok


def _refresh_ads() -> bool:
    any_ok = False
    accounts = state_store.get_ads_accounts()
    for key, customer_id in _CUSTOMER_IDS.items():
        if not customer_id:
            continue
        try:
            metrics = google_ads.pull_account_metrics(customer_id)
        except NotConfigured:
            continue
        except Exception:
            logger.exception("dashboard refresh: ads account %s failed", key)
            continue
        setattr(accounts, key, AdsAccountMetrics(**metrics))
        any_ok = True
    if any_ok:
        state_store.set_ads_accounts(accounts)
    return any_ok


def _refresh_website() -> bool:
    result: dict = {}
    try:
        result.update(ga4.pull_traffic_stats())
    except NotConfigured:
        pass
    except Exception:
        logger.exception("dashboard refresh: ga4 failed")

    try:
        orders = site_orders.pull_today_orders()
        result["orders"] = orders.get("orders", 0)
    except NotConfigured:
        pass
    except Exception:
        logger.exception("dashboard refresh: site orders failed")

    if not result:
        return False
    current = state_store.get_website_stats()
    state_store.set_website_stats(WebsiteStats(
        visitors=result.get("visitors", current.visitors),
        orders=result.get("orders", current.orders),
        conversion_rate=result.get("conversion_rate", current.conversion_rate),
        trend=result.get("trend", current.trend),
    ))
    return True

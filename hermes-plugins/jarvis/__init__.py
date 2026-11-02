"""Jarvis Hermes plugin — wires every toolset's schemas/handlers to
ctx.register_tool(). See docs/architecture.md for how this fits together
with bridge/ and shared/.

Install by symlinking this directory into ~/.hermes/plugins/jarvis — see
scripts/link-plugin.sh — and make sure `shared` is importable from the same
Python environment Hermes runs in (`pip install -e .` from the repo root,
in that environment).
"""
from __future__ import annotations

import os
from pathlib import Path


def _load_project_env() -> None:
    """Hermes only loads ~/.hermes/.env, but the specialists need the project's
    own settings too (Zernio, YouTube trends, voice/video options, skip
    tracing...). Load ~/your Jarvis folder/.env without overriding anything
    Hermes already set, and resolve relative paths against the project root.
    Runs before the tool modules import, since some read env at import time."""
    root = Path(__file__).resolve().parents[2]
    try:
        from dotenv import dotenv_values
    except ImportError:
        return
    for k, v in dotenv_values(root / ".env").items():
        if v is None or k in os.environ:
            continue
        if k.endswith("_PATH") or k.endswith("_DIR"):
            p = Path(v).expanduser()
            v = str(p if p.is_absolute() else (root / p).resolve())
        os.environ[k] = v


_load_project_env()

from . import (
    specialists,
    tools_calendar,
    tools_ads,
    tools_ads_pro,
    tools_cre,
    tools_email_triage,
    tools_market,
    tools_uploads,
    tools_browser,
    tools_gmail,
    tools_history,
    tools_insights,
    tools_leads,
    tools_mailbox,
    tools_real_estate,
    tools_social,
    tools_social_studio,
    tools_trading,
    tools_tickets,
    tools_jobs,
    tools_records,
    tools_website,
)

# check_fn gates: a tool simply doesn't appear in the LLM's tool list if its
# required credentials aren't configured yet, instead of appearing and then
# failing every call. Toolsets with no meaningful "unconfigured" state
# (real estate's pure-math tools) have no check_fn.
_TOOLSET_CHECKS = {
    "gmail": lambda: bool(os.environ.get("GMAIL_CREDENTIALS_PATH")),
    "email_pro": lambda: True,
    "google_ads": lambda: bool(os.environ.get("GOOGLE_ADS_DEVELOPER_TOKEN")),
    "google_ads_pro": lambda: bool(os.environ.get("GOOGLE_ADS_DEVELOPER_TOKEN")),
    "website": lambda: bool(os.environ.get("GA4_PROPERTY_ID") or os.environ.get("SITE_ORDERS_API_URL")),
    "social": lambda: bool(os.environ.get("META_APP_ID") or os.environ.get("TIKTOK_CLIENT_KEY")),
}

def _subset(module, include=None, exclude=None):
    """Register only some of a module's tools under a toolset (so the same
    tool is never registered twice, and Jarvis/specialists get exactly the
    tools meant for them)."""
    import types
    names = [n for n in module.HANDLERS if (include is None or n in include) and n not in (exclude or set())]
    return types.SimpleNamespace(SCHEMAS={n: module.SCHEMAS[n] for n in names},
                                 HANDLERS={n: module.HANDLERS[n] for n in names})


_MODULES = [
    ("gmail", tools_gmail),
    ("mailbox", tools_mailbox),
    ("google_ads", tools_ads),
    # Only the Ads Strategist uses these (not enabled for Jarvis directly).
    ("google_ads_pro", tools_ads_pro),
    ("website", tools_website),
    ("social", tools_social),
    ("real_estate", tools_real_estate),
    ("insights", tools_insights),
    # Specialists: Jarvis delegates to these professionals via ask_specialist.
    # market/uploads/property-metrics tools are registered as their own
    # toolsets so they can be enabled for Jarvis directly too if wanted, but
    # by default only the specialists use them (see specialists.py).
    ("specialists", specialists),
    ("market", tools_market),
    ("uploads", tools_uploads),
    ("real_estate", tools_cre),
    ("history", tools_history),
    # Social Media Manager studio (trends, make video). social_review is
    # __OWNER__'s approve/reject — enabled for Jarvis via the social toolset
    # below, never given to the manager.
    # Oct 22: social_performance lives ONLY in social_review so Jarvis has it (it was registered under social_studio
    # first, which made the social_review copy get rejected and left Jarvis guessing with social_post_status).
    ("social_studio", _subset(tools_social_studio, exclude={"social_performance", "library_list", "library_show", "library_email_draft", "team_calendar_add", "team_calendar_list", "team_calendar_remove", "team_calendar_skip", "voicemails", "leads_show", "social_review", "social_drafts", "social_publish", "social_post_status", "social_scheduled", "social_show_videos", "social_delete", "social_revise", "briefing_today", "ads_show_reports"})),
    ("social_review", _subset(tools_social_studio, include={"library_list", "library_show", "library_email_draft", "team_calendar_add", "team_calendar_list", "team_calendar_remove", "team_calendar_skip", "voicemails", "leads_show", "social_review", "social_drafts", "social_publish", "social_post_status", "social_performance", "social_scheduled", "social_show_videos", "social_delete", "social_revise", "briefing_today", "ads_show_reports"})),
    # Market Analyst only: technicals, snapshot, watchlist, paper trading (no real orders).
    ("trading", tools_trading),
    # Executive Assistant only: triage + tidy.
    ("email_pro", tools_email_triage),
    # Apple Calendar (Coordinator; Jarvis can also add when __OWNER__ asks).
    ("calendar", tools_calendar),
    # Coordinator: local games under your price limit (SeatGeek), Oct 22.
    ("tickets", tools_tickets),
    # Career Agent: LinkedIn jobs, tailored resumes/cover letters, application tracker (Oct 22).
    ("jobs", tools_jobs),
    # Oct 24: exact records of what every agent did (Jarvis answers activity questions only from these).
    ("records", tools_records),
    # Real Estate Analyst only: tracker screening + capped owner lookups.
    ("real_estate_pro", tools_leads),
    # Named "jarvis_browser", not "browser" — that name collides with
    # Hermes's own built-in headless browser toolset (same key), which
    # silently merges plugin tools into it and flips it enabled instead of
    # registering a separate plugin toolset. Verified live: registering
    # under "browser" made `hermes tools list` show the built-in toolset
    # as enabled with no new entry under "Plugin toolsets" at all.
    ("jarvis_browser", tools_browser),
]


def register(ctx) -> None:
    for toolset, module in _MODULES:
        check_fn = _TOOLSET_CHECKS.get(toolset)
        for name, handler in module.HANDLERS.items():
            ctx.register_tool(
                name=name,
                toolset=toolset,
                schema=module.SCHEMAS[name],
                handler=handler,
                check_fn=check_fn,
            )

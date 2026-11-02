"""Shared "is this message important" heuristic — used by both the Gmail
and mailbox Hermes toolsets (hermes-plugins/jarvis/tools_gmail.py,
tools_mailbox.py) and the bridge's own background dashboard refresh
(bridge/jarvis_bridge/dashboard_refresh.py), which can't import
hermes-plugins directly (it's loaded specially by Hermes, not a normal
importable package — "hermes-plugins" isn't even a valid module name,
hyphens aren't allowed). Living in shared/ lets all three use one
definition instead of three copies drifting apart.

Env-configured rather than hardcoded so it doesn't need a code change to
tune:
  GMAIL_IMPORTANT_SENDERS="boss@x.com,partner@y.com"
  GMAIL_IMPORTANT_KEYWORDS="urgent,contract,invoice"
"""
from __future__ import annotations

import os


def classify(sender: str, subject: str, snippet: str) -> tuple[bool, str | None]:
    known_senders = [s.strip().lower() for s in os.environ.get("GMAIL_IMPORTANT_SENDERS", "").split(",") if s.strip()]
    keywords = [k.strip().lower() for k in os.environ.get("GMAIL_IMPORTANT_KEYWORDS", "").split(",") if k.strip()]
    text = f"{sender} {subject} {snippet}".lower()
    for s in known_senders:
        if s in text:
            return True, f"known sender: {s}"
    for k in keywords:
        if k in text:
            return True, f"keyword: {k}"
    return False, None

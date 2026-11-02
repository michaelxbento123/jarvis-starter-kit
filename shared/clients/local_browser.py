"""Opens dashboards in the user's default system browser — for showing
things Jarvis is talking about, not for browsing the web autonomously.

Deliberately a small fixed allowlist rather than a generic "open any URL"
tool: untrusted content flows through Jarvis's context all the time
(email bodies, ad copy), and a generic version would be a real
prompt-injection opening — a malicious email could try to get Jarvis to
open a phishing link. Add new destinations by adding to DASHBOARDS below,
never by exposing a raw url parameter to a tool schema.
"""
from __future__ import annotations

import subprocess

DASHBOARDS = {
    "google_ads": "https://ads.google.com/aw/overview",
    "gmail": "https://mail.google.com/mail/u/0/#inbox",
    "icloud_mail": "https://www.icloud.com/mail",
}


def open_dashboard(name: str) -> None:
    url = DASHBOARDS.get(name)
    if url is None:
        raise ValueError(f"unknown dashboard {name!r}, expected one of {list(DASHBOARDS)}")
    __import__("shared.kit", fromlist=["x"]).open_path(url)

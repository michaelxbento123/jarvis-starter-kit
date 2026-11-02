#!/usr/bin/env python3
"""One-time OAuth flow to get a refresh token for the Google Ads API.

Reuses the same OAuth client (GMAIL_CREDENTIALS_PATH) already set up for
Gmail — Google Ads just needs its own scope consented to, not a whole new
Cloud Console app. Unlike Gmail, Google Ads reporting is single-account by
design (one business, matching the original build spec), so the resulting
refresh token goes in .env as GOOGLE_ADS_REFRESH_TOKEN rather than into
jarvis.db like the multi-account Gmail/mailbox tokens.

Before running this:
  1. Enable "Google Ads API" in the same Google Cloud project used for
     Gmail (console.cloud.google.com -> APIs & Services -> Library).
  2. Make sure GMAIL_CREDENTIALS_PATH is set (it already is, from Gmail setup).

Usage:
    ./.venv/bin/python3 scripts/get_google_ads_refresh_token.py

Opens your browser for the consent screen (same account you'll use for
Google Ads access), then prints the refresh token to put in .env.
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from dotenv import load_dotenv  # noqa: E402

load_dotenv()

SCOPES = ["https://www.googleapis.com/auth/adwords"]


def main() -> None:
    creds_path = os.environ.get("GMAIL_CREDENTIALS_PATH")
    if not creds_path:
        print("GMAIL_CREDENTIALS_PATH is not set in .env — run the Gmail setup first, "
              "this script reuses that same OAuth client.", file=sys.stderr)
        sys.exit(1)

    from google_auth_oauthlib.flow import InstalledAppFlow

    flow = InstalledAppFlow.from_client_secrets_file(creds_path, SCOPES)
    creds = flow.run_local_server(port=0)

    print()
    print("Success. Add this to .env:")
    print(f"GOOGLE_ADS_REFRESH_TOKEN={creds.refresh_token}")


if __name__ == "__main__":
    main()

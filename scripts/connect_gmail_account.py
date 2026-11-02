#!/usr/bin/env python3
"""One-time interactive Gmail account connection.

Usage:
    ./.venv/bin/python3 scripts/connect_gmail_account.py <account_id>

Examples:
    ./.venv/bin/python3 scripts/connect_gmail_account.py personal
    ./.venv/bin/python3 scripts/connect_gmail_account.py work

Opens your browser for the standard Google consent screen. Once you click
Allow, the account is registered in jarvis.db and every Gmail tool can
address it by <account_id> — see hermes-plugins/jarvis/tools_gmail.py.

Run this from the repo root so `shared` is importable, and make sure
GMAIL_CREDENTIALS_PATH is set (in .env or the environment) first — see
docs/credentials.md.
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from dotenv import load_dotenv  # noqa: E402

load_dotenv()

from shared.clients import gmail  # noqa: E402


def main() -> None:
    if len(sys.argv) != 2:
        print("usage: connect_gmail_account.py <account_id>", file=sys.stderr)
        sys.exit(1)

    account_id = sys.argv[1]
    email = gmail.connect_account(account_id)
    print(f"Connected {email} as account_id={account_id!r}. Restart `hermes gateway` to pick it up.")


if __name__ == "__main__":
    main()

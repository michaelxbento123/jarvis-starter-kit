#!/usr/bin/env python3
"""One-time mailbox connection for iCloud, personal Outlook, or any other
IMAP/SMTP provider.

Run this yourself in Terminal. It prompts for your app-specific password
locally (hidden input, via getpass) — that password is used only to test
the login against your provider and is then stored in jarvis.db; it never
appears in this script's arguments, in shell history, or anywhere Claude
(or anyone else) can see it. Never paste a password into a chat.

Usage:
    ./.venv/bin/python3 scripts/connect_mailbox_account.py <account_id> <provider> [email]
    provider: icloud | outlook | imap  (imap = custom, will also prompt for hosts)

Examples:
    ./.venv/bin/python3 scripts/connect_mailbox_account.py icloud-personal icloud
    ./.venv/bin/python3 scripts/connect_mailbox_account.py outlook-personal outlook

Where to get an app-specific password:
    iCloud:  appleid.apple.com -> Sign-In and Security -> App-Specific Passwords
    Outlook: account.live.com/proofs/AppPassword (requires 2-step verification
             enabled first) -- or Microsoft account -> Security -> Advanced
             security options -> App passwords
"""
from __future__ import annotations

import getpass
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from dotenv import load_dotenv  # noqa: E402

load_dotenv()

from shared.clients import mailbox  # noqa: E402


def main() -> None:
    if len(sys.argv) < 3:
        print(__doc__, file=sys.stderr)
        sys.exit(1)

    account_id, provider = sys.argv[1], sys.argv[2]
    if provider not in ("icloud", "outlook", "imap"):
        print(f"unknown provider {provider!r} — expected icloud, outlook, or imap", file=sys.stderr)
        sys.exit(1)

    email_address = sys.argv[3] if len(sys.argv) > 3 else input("Email address: ").strip()

    imap_host = imap_port = smtp_host = smtp_port = None
    if provider == "imap":
        imap_host = input("IMAP host (e.g. imap.example.com): ").strip()
        imap_port = int(input("IMAP port [993]: ").strip() or "993")
        smtp_host = input("SMTP host (e.g. smtp.example.com): ").strip()
        smtp_port = int(input("SMTP port [587]: ").strip() or "587")

    password = getpass.getpass(f"App-specific password for {email_address}: ")

    try:
        mailbox.connect_account(
            account_id, provider, email_address, password,
            imap_host=imap_host, imap_port=imap_port,
            smtp_host=smtp_host, smtp_port=smtp_port,
        )
    except Exception as e:
        print(f"Failed to connect: {e}", file=sys.stderr)
        sys.exit(1)

    print(f"Connected {email_address} as account_id={account_id!r}. Restart `hermes gateway` to pick it up.")


if __name__ == "__main__":
    main()

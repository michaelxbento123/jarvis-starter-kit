#!/usr/bin/env python3
"""Connect Accounts - links your email, calendar and Google Ads to the assistant (run after Setup).

Double-click "Connect Accounts (Mac).command" or "Connect Accounts (Windows).bat". You always sign in yourself:
passwords are typed into Google's/Apple's own page or into a hidden prompt here, and are never shown or shared.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from setup import ENV, KIT_ROOT, hermes_home, read_env, say, venv_bin, write_env, yes, ask  # noqa: E402


def gmail() -> None:
    if not read_env(ENV).get("GMAIL_CREDENTIALS_PATH"):
        say("First make your Google OAuth file (SETUP GUIDE, 'Connect your accounts' -> Gmail) and paste its path in Setup.")
        return
    name = ask("A short name for this inbox (e.g. personal, work)", "personal")
    subprocess.run([str(venv_bin("python")), str(KIT_ROOT / "scripts" / "connect_gmail_account.py"), name], cwd=KIT_ROOT)


def mailbox(provider: str) -> None:
    say("You'll be asked for an APP-SPECIFIC password (hidden as you type) - not your normal password.")
    if provider == "icloud":
        say("Make one at appleid.apple.com -> Sign-In and Security -> App-Specific Passwords.")
    else:
        say("Make one at account.live.com/proofs/AppPassword (2-step verification must be on).")
    name = ask("A short name for this inbox", provider)
    subprocess.run([str(venv_bin("python")), str(KIT_ROOT / "scripts" / "connect_mailbox_account.py"), name, provider],
                   cwd=KIT_ROOT)
    if provider == "icloud":
        say("The Coordinator's calendar uses this iCloud sign-in too.")


def google_ads() -> None:
    creds = read_env(ENV).get("GMAIL_CREDENTIALS_PATH")
    if not creds:
        say("Google Ads uses the same Google OAuth file as Gmail - set that up first (SETUP GUIDE, Gmail).")
        return
    from google_auth_oauthlib.flow import InstalledAppFlow
    say("A browser window opens - sign in with the Google account that can see your Google Ads.")
    flow = InstalledAppFlow.from_client_secrets_file(creds, ["https://www.googleapis.com/auth/adwords"])
    c = flow.run_local_server(port=0)
    write_env(ENV, {"GOOGLE_ADS_REFRESH_TOKEN": c.refresh_token})
    write_env(hermes_home() / ".env", {"GOOGLE_ADS_REFRESH_TOKEN": c.refresh_token})
    say("Saved. Now run Setup again to fill in your developer token and account IDs if you haven't.")


def main() -> None:
    if not venv_bin("python").exists():
        raise SystemExit("Run Setup first (it installs what this needs).")
    options = [("Gmail", gmail), ("iCloud mail and calendar", lambda: mailbox("icloud")),
               ("Outlook / Hotmail mail", lambda: mailbox("outlook")), ("Google Ads", google_ads)]
    while True:
        say("\nCONNECT ACCOUNTS")
        for i, (label, _) in enumerate(options, 1):
            say(f"  {i}. {label}")
        say("  0. Done")
        pick = ask("Type a number and press Enter", "0")
        if pick == "0":
            break
        if pick.isdigit() and 1 <= int(pick) <= len(options):
            try:
                options[int(pick) - 1][1]()
            except Exception as e:
                say(f"That didn't work: {e}")
        else:
            say("Please type one of the numbers shown.")
    say("Restart the assistant (Stop, then Start) so it picks up the new connections.")


if __name__ == "__main__":
    main()

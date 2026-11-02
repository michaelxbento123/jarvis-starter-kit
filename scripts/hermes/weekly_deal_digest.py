#!/usr/bin/env python3
"""Weekly real estate deal digest — same mechanism as morning_briefing.py.

Morning briefing job — run by Hermes's own cron scheduler (see
scripts/schedule_morning_briefing.sh for the `hermes cron create` command
that installs this).

Deliberately does NOT call the LLM itself (this script runs under
`hermes cron create --no-agent`, meaning Hermes skips its own agent step
entirely for this job). Instead it POSTs straight to the bridge's
/api/turn endpoint — the exact same entry point the UI's command bar
uses — so the briefing gets the full existing pipeline for free: Hermes
reasoning, tool calls, state broadcast to the UI, TTS if configured. No
new bridge/UI code needed for a "proactive" briefing to work; from the
bridge's point of view this is indistinguishable from the user having
typed the prompt themselves.

Must live under ~/.hermes/scripts/ for `hermes cron --script` to find it
(that's a hard requirement of the cron subsystem, not a choice made
here) — see scripts/schedule_morning_briefing.sh, which copies this file
into place. A symlink back into this repo was tried first and rejected
by Hermes's own path-traversal check (it validates the resolved path
stays inside ~/.hermes/scripts/), so it's a real copy — re-run that
script after editing this file to pick up changes.
"""
from __future__ import annotations

def _kit_on(agent, feature=None):
    """Starter Kit: skip this scheduled job when its agent or feature is turned off in setup (kit/settings.json)."""
    import json as _json
    from pathlib import Path as _P
    try:
        s = _json.loads((_P(r"__KIT_ROOT__") / "kit" / "settings.json").read_text(encoding="utf-8"))
    except Exception:
        return True
    a = (s.get("agents") or {}).get(agent)
    if a is None:
        return True
    if not a.get("enabled", True):
        return False
    return feature is None or bool((a.get("features") or {}).get(feature, True))


import json
import urllib.error
import urllib.request

BRIDGE_URL = "http://127.0.0.1:8765/api/turn"

PROMPT = (
    "Weekly deal digest. Ask the real_estate_analyst specialist to: find the "
    "newest the Lead Tracker in the uploads folder and screen it with "
    "leads_screen; give me the top 5 leads that pass every criterion, ranked, "
    "with the numbers where the tracker has enough data; list which promising "
    "leads still need flood zone, structure or MLS checks; and say how many "
    "were rejected and the main reasons. Do NOT run owner lookups for this "
    "digest; just say which owners would be worth looking up. If no tracker "
    "has been uploaded, say so. Keep it short and address me as sir."
)


def main() -> None:
    if not _kit_on('real_estate_analyst', None):
        print('This job is turned off in setup (kit/settings.json) — nothing to do.')
        return
    body = json.dumps({"prompt": PROMPT}).encode()
    req = urllib.request.Request(
        BRIDGE_URL, data=body, headers={"Content-Type": "application/json"}, method="POST"
    )
    try:
        # Verified live (2026-07-14): a full briefing — 4 email accounts
        # plus both Ads accounts — took ~10-13 minutes end to end on the
        # local model. 1800s gives real headroom above that rather than
        # cutting off a briefing that's still genuinely working; this is
        # a background cron job, nothing is blocked waiting on it.
        with urllib.request.urlopen(req, timeout=1800) as resp:
            print(resp.read().decode())
    except (urllib.error.URLError, TimeoutError) as e:
        # --no-agent mode delivers stdout verbatim and treats empty
        # stdout as "silent" — so a bridge that's down (or a turn that
        # somehow runs past 1800s) just skips this morning's briefing
        # quietly instead of erroring loudly at 8am. Note: the underlying
        # Hermes run isn't cancelled just because this script's own HTTP
        # client gives up — it keeps running server-side and still
        # updates the UI/state when it finishes, this except clause only
        # affects what this cron job itself reports.
        print(f"morning briefing script timed out or failed to reach bridge: {e}")


if __name__ == "__main__":
    main()

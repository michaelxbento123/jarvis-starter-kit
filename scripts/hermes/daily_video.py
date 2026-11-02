#!/usr/bin/env python3
"""Daily social video draft — same mechanism as morning_briefing.py.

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
    "New video. Ask the social_media_manager specialist to create one new "
    "original short video draft for my review (one of up to 6 made each "
    "morning — only as many as today's open posting times need): it picks the next category from my the social page "
    "topic bank (social_next_topic) and a brand-new idea never used before, "
    "tied to what's trending when possible, "
    "following the style guide and all my past feedback. Then tell me "
    "the title, why that topic, and that it's ready to watch. Keep it short "
    "and address me as sir."
)


def main() -> None:
    if not _kit_on('social_media_manager', 'daily_video_drafts'):
        print('This job is turned off in setup (kit/settings.json) — nothing to do.')
        return
    """Makes the morning's videos one after another (default 6, JARVIS_VIDEOS_PER_DAY) starting at
    6:00am, so all are waiting for __OWNER__ well before 9:00. Uses the bridge's video queue, which
    always actually makes them (each in a different category) and reports each one."""
    import os
    count = int(os.environ.get("JARVIS_VIDEOS_PER_DAY", "6"))
    url = BRIDGE_URL.rsplit("/api/", 1)[0] + "/api/social/make-videos"
    body = json.dumps({"count": count, "wait": True, "timeout": 5400, "source": "morning",
                       "request": f"Make {count} new videos for this morning, each in a different category."}).encode()
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=5700) as resp:
            print(json.loads(resp.read().decode()).get("status", ""))
    except (urllib.error.URLError, TimeoutError) as e:
        print(f"Couldn't make the morning videos: {e}")


def _skipped_today() -> bool:
    """__OWNER__ can skip this job for a day on the Jarvis team calendar ("Skip this day")."""
    import json as _j
    import urllib.request as _u
    try:
        with _u.urlopen("http://127.0.0.1:8765/api/calendar/skipped?rid=" + "job:video drafts".replace(" ", "%20"), timeout=10) as r:
            return bool(_j.loads(r.read().decode()).get("skipped"))
    except Exception:
        return False


if __name__ == "__main__":
    if _skipped_today():
        print("Skipped today (__OWNER__ skipped it on the team calendar).")
    else:
        main()

#!/usr/bin/env python3
"""Every morning at 6:30: the Real Estate Analyst's property hunt (shared/property_scan.py) — scans the
Florida DOR tax roll for __OWNER__'s target properties, checks FEMA flood zone X, and adds new
matches to the Lead Tracker (add-only). Results feed the 8:32 meeting with Jarvis and the dashboard."""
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
import sys
import urllib.request
from pathlib import Path

ROOT = Path(r"__KIT_ROOT__")   # set by the setup wizard to this kit's folder
sys.path.insert(0, str(ROOT))


def main() -> None:
    if not _kit_on('real_estate_analyst', 'property_hunt'):
        print('This job is turned off in setup (kit/settings.json) — nothing to do.')
        return
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
    from shared import property_scan
    r = property_scan.scan()
    added = r.get("added", [])
    if not added and not r.get("errors"):
        return   # daily now (Oct 21): only speak up when something new turns up
    msg = (f"Sir, this morning's property scan found {len(added)} new propert{'y' if len(added) == 1 else 'ies'} that fit your "
           f"criteria and added {'it' if len(added) == 1 else 'them'} to the Lead Tracker." if added else
           "Sir, this morning's property scan found no new properties that fit your criteria.")
    if r.get("errors"):
        msg += " Notes: " + "; ".join(r["errors"][:3])
    try:
        req = urllib.request.Request("http://127.0.0.1:8765/api/notify", data=json.dumps({"text": msg}).encode(),
                                     headers={"Content-Type": "application/json"}, method="POST")
        urllib.request.urlopen(req, timeout=20).read()
    except Exception:
        pass
    print(msg)


def _skipped_today() -> bool:
    """__OWNER__ can skip this job for a day on the Jarvis team calendar ("Skip this day")."""
    import json as _j
    import urllib.request as _u
    try:
        with _u.urlopen("http://127.0.0.1:8765/api/calendar/skipped?rid=" + "job:property hunt".replace(" ", "%20"), timeout=10) as r:
            return bool(_j.loads(r.read().decode()).get("skipped"))
    except Exception:
        return False


if __name__ == "__main__":
    if _skipped_today():
        print("Skipped today (__OWNER__ skipped it on the team calendar).")
    else:
        main()

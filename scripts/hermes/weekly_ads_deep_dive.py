#!/usr/bin/env python3
"""Fridays 10:00am: the Ads Strategist's weekly deep dive on both Google Ads accounts —
tracking health, performance (Google Ads' own numbers), wasted spend, devices / locations /
hours / weekdays / ads, and a ranked action plan with click-by-click steps.
Saved to journal/ads/ and readable on the Ads Strategist card. Recommend-only."""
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


import importlib.util
import json
import sys
import urllib.request
from pathlib import Path

ROOT = Path(r"__KIT_ROOT__")   # set by the setup wizard to this kit's folder
sys.path.insert(0, str(ROOT))

REQUEST = """Weekly deep dive on every Google Ads account set up in this kit (main and, if set up, brand).
For each account, in this order:
1. ads_tracking_health — can the numbers be trusted? Lead with any problem.
2. ads_profit_check for days=7 and days=30 — spend, sales, revenue, ROAS and cost per sale from Google Ads,
   which campaigns perform best and worst.
3. ads_wasted_spend days=30 — clear waste only, the dollars, and the negative keyword list.
4. ads_segments by device, location, hour, weekday and ad (days=30) — only call out differences big enough to act on
   (enough clicks and sales), with the numbers.
Then write ONE plain-text deep dive: a 3-line summary per account (spend, sales, cost per sale, the one thing to do), then
a RANKED ACTION PLAN across both accounts — each action with the numbers behind it, the expected impact in dollars,
and exact click-by-click steps in Google Ads. Recommend-only: __OWNER__ makes every change.
Save it with ads_save_deep_dive, then reply with the 3-line summaries."""


def main() -> None:
    if not _kit_on('ads_strategist', 'weekly_deep_dive'):
        print('This job is turned off in setup (kit/settings.json) — nothing to do.')
        return
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
    load_dotenv(__import__("shared.kit", fromlist=["x"]).hermes_home() / ".env")
    pdir = ROOT / "hermes-plugins" / "jarvis"
    spec = importlib.util.spec_from_file_location("jarvis_plugin", pdir / "__init__.py", submodule_search_locations=[str(pdir)])
    mod = importlib.util.module_from_spec(spec)
    sys.modules["jarvis_plugin"] = mod
    spec.loader.exec_module(mod)
    S = sys.modules["jarvis_plugin.specialists"]
    r = S.run_specialist("ads_strategist", REQUEST, deadline_s=900)
    msg = "Sir, the Ads Strategist's weekly deep dive is ready on its card.\n\n" + r.get("answer", "")[:900]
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
        with _u.urlopen("http://127.0.0.1:8765/api/calendar/skipped?rid=" + "job:weekly ads deep dive".replace(" ", "%20"), timeout=10) as r:
            return bool(_j.loads(r.read().decode()).get("skipped"))
    except Exception:
        return False


if __name__ == "__main__":
    if _skipped_today():
        print("Skipped today (__OWNER__ skipped it on the team calendar).")
    else:
        main()

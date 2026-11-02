#!/usr/bin/env python3
"""1st of each month, 10:00am: the Ads Strategist writes a plain-English report for
each business (the ones typed in setup) and delivers it to the OWNER only —
it waits on his Jarvis dashboard for review/notes, and goes to his Gmail only when he says. Runs the specialist directly (like the morning
briefing) and tells Jarvis's screen when the drafts are ready."""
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
import time
import urllib.request
from pathlib import Path

ROOT = Path(r"__KIT_ROOT__")   # set by the setup wizard to this kit's folder
sys.path.insert(0, str(ROOT))


def main() -> None:
    if not _kit_on('ads_strategist', 'monthly_owner_reports'):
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
    last_month = time.strftime("%B %Y", time.localtime(time.time() - 15 * 86400))
    lines = []
    from shared.kit import ADS_NAMES
    for account, name in ADS_NAMES.items():
        r = S.run_specialist("ads_strategist", (
            f"Write the monthly Google Ads report for the owner of {name} (the '{account}' account) covering {last_month}. "
            f"Use ads_profit_check with days=30 and the other reports for the facts, then save it with "
            f"ads_owner_report_draft (account='{account}', subject like '{name} — Google Ads report, {last_month}'). "
            f"Plain English for a busy, non-technical owner; real numbers only; signed as __OWNER__."), deadline_s=600)
        lines.append(f"{name}: {r.get('answer', '')[:300]}")
    msg = ("Sir, this month's owner reports are ready for you on the Ads Strategist card. "
           "Read them there, send notes if anything should change, and put them in your Gmail when you're happy.\n\n") + "\n\n".join(lines)
    try:
        req = urllib.request.Request("http://127.0.0.1:8765/api/notify", data=json.dumps({"text": msg}).encode(),
                                     headers={"Content-Type": "application/json"}, method="POST")
        urllib.request.urlopen(req, timeout=20).read()
        req = urllib.request.Request("http://127.0.0.1:8765/api/ads/reports/show", data=b"{}",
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
        with _u.urlopen("http://127.0.0.1:8765/api/calendar/skipped?rid=" + "job:monthly owner reports".replace(" ", "%20"), timeout=10) as r:
            return bool(_j.loads(r.read().decode()).get("skipped"))
    except Exception:
        return False


if __name__ == "__main__":
    if _skipped_today():
        print("Skipped today (__OWNER__ skipped it on the team calendar).")
    else:
        main()

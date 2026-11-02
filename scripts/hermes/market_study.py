#!/usr/bin/env python3
"""Weekdays 4:30pm, after the US market closes: the Market Analyst studies — today's market
news, its own paper trades, and one professional strategy topic (rotating) — and saves the
lessons worth keeping to its playbook (data/market_playbook.md), which it reads before every
analysis. Quiet: nothing is shown or spoken; the lessons show up in its next briefings."""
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
import sys
import time
from pathlib import Path

ROOT = Path(r"__KIT_ROOT__")   # set by the setup wizard to this kit's folder
sys.path.insert(0, str(ROOT))

TOPICS = [
    "position sizing and risk per trade (fixed fractional, ATR-based stops)",
    "trend following with moving averages: when it works and when it whipsaws",
    "breakouts on volume and how to filter false breakouts",
    "mean reversion with RSI and Bollinger Bands, and its failure modes",
    "trading around earnings: implied moves and gap risk",
    "market regimes: reading VIX, yields, the dollar and breadth",
    "swing trade management: scaling out, trailing stops, time stops",
    "long-term investing: valuation basics (P/E, free cash flow, moat)",
    "trading psychology and the common mistakes in a trading journal",
    "sector rotation and relative strength",
    "crypto market structure: bitcoin cycles, funding and leverage risk",
    "macro calendar: CPI, jobs report, Fed meetings and how markets react",
]


def main() -> None:
    if not _kit_on('swing_trader', 'market_study'):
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
    topic = TOPICS[time.localtime().tm_yday % len(TOPICS)]
    r = S.run_specialist("swing_trader", (
        "Study session (after the close). 1) Read your playbook (it includes the BOOKS you've read and their core "
        "principles) and trading_rules. 2) Pick one principle from your books that applies to today's market or your open "
        "trades, check it against today's real data, and save how you'll apply it with market_playbook_save (kind=library, "
        "source = the book title and author). 3) Closed practice trades missing a lesson (paper_portfolio): write each one with "
        "trade_lesson_save — state what actually happened (entry, exit, profit/loss, why it closed) and the takeaway; then save "
        "1-3 hands-on lessons from today's own trading with market_playbook_save (kind=hands_on). "
        "4) Today's market: what moved and why — market_snapshot, market_news, web_search and web_read the actual articles "
        "(two reputable sources for anything important) — and save 1-3 lessons on what today's news means for trading going "
        "forward with market_playbook_save (kind=news), each with the real article title and link. "
        f"5) Strategy study — today's topic: {topic} — from reputable sources via web_search and web_read (kind=strategy). "
        "Save only practical lessons worth keeping, each with its REAL source — never invent a source or link. "
        "Reply with the lessons you saved."), deadline_s=900)
    print(r.get("answer", "")[:1500])


def _skipped_today() -> bool:
    """__OWNER__ can skip this job for a day on the Jarvis team calendar ("Skip this day")."""
    import json as _j
    import urllib.request as _u
    try:
        with _u.urlopen("http://127.0.0.1:8765/api/calendar/skipped?rid=" + "job:market study".replace(" ", "%20"), timeout=10) as r:
            return bool(_j.loads(r.read().decode()).get("skipped"))
    except Exception:
        return False


if __name__ == "__main__":
    if _skipped_today():
        print("Skipped today (__OWNER__ skipped it on the team calendar).")
    else:
        main()

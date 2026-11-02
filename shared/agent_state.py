"""Agents __OWNER__ can put to sleep (e.g. Fantasy Football after the season). A sleeping agent's card is
hidden, its scheduled jobs don't run, and it's left out of the team board. data/agent_state.json."""
from __future__ import annotations

import json
import time
from pathlib import Path

P = Path(__file__).resolve().parents[1] / "data" / "agent_state.json"
SLEEPABLE = {"fantasy_football": "Fantasy Football"}


def _load() -> dict:
    try:
        return json.loads(P.read_text())
    except Exception:
        return {}


def asleep(key: str) -> bool:
    return bool(_load().get(key, {}).get("asleep"))


def set_asleep(key: str, value: bool) -> dict:
    if key not in SLEEPABLE:
        return {"ok": False, "message": "That agent can't be put to sleep."}
    d = _load()
    d[key] = {"asleep": value, "since": time.strftime("%Y-%m-%d %H:%M")}
    P.parent.mkdir(exist_ok=True)
    P.write_text(json.dumps(d, indent=1))
    try:
        from shared import decisions
        decisions.record("agents", "approved", f"{SLEEPABLE[key]} {'put to sleep' if value else 'woken up'}")
    except Exception:
        pass
    name = SLEEPABLE[key]
    return {"ok": True, "message": (f"{name} is asleep: its card is hidden and its schedule is paused. I'll ask in mid-August "
                                    "if you want it back for the new season (or just tell Jarvis to wake it up)." if value
                                    else f"{name} is awake again — its card and schedule are back.")}


def sleeping() -> list[str]:
    return [k for k in SLEEPABLE if asleep(k)]

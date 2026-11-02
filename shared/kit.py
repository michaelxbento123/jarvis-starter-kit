"""Starter Kit settings: who owns this assistant, what it's called, which agents and features are on, and each
agent's personal details. Everything reads from kit/settings.json (made by the setup wizard). If that file is
missing, every agent and feature counts as ON with blank personal details, so the code never crashes.

    from shared import kit
    kit.owner()                      -> "Alex"
    kit.assistant()                  -> "Jarvis"
    kit.on("career_agent")           -> True if that agent is turned on
    kit.on("career_agent", "cover_letters")  -> True if the agent AND that feature are on
    kit.personal("fantasy_football", "team_name")  -> what the owner typed in setup ("" if blank)
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KIT = ROOT / "kit"
SETTINGS = KIT / "settings.json"
CATALOG = KIT / "catalog.json"

_cache: dict = {"t": 0.0, "mtime": None, "data": None}


def _load() -> dict:
    """Re-reads settings.json when it changes (checked at most every 5 seconds)."""
    now = time.time()
    if _cache["data"] is not None and now - _cache["t"] < 5:
        return _cache["data"]
    _cache["t"] = now
    try:
        m = SETTINGS.stat().st_mtime
    except OSError:
        _cache["data"] = {}
        return {}
    if m != _cache["mtime"]:
        try:
            _cache["data"] = json.loads(SETTINGS.read_text(encoding="utf-8"))
            _cache["mtime"] = m
        except Exception:
            _cache["data"] = _cache["data"] or {}
    return _cache["data"]


def settings() -> dict:
    return _load()


def catalog() -> dict:
    try:
        return json.loads(CATALOG.read_text(encoding="utf-8"))
    except Exception:
        return {"agents": {}}


def owner() -> str:
    return (_load().get("owner") or {}).get("name") or "the owner"


def owner_full() -> str:
    o = _load().get("owner") or {}
    return o.get("full_name") or o.get("name") or "the owner"


def owner_info(key: str, default=""):
    return (_load().get("owner") or {}).get(key, default) or default


def assistant() -> str:
    return (_load().get("assistant") or {}).get("name") or "Jarvis"


def timezone() -> str:
    return owner_info("timezone", "America/New_York")


def quiet_hours() -> tuple[int, int]:
    """(start, end) hours when the assistant stays silent, e.g. (22, 9) = quiet 10pm to 9am."""
    q = owner_info("quiet_hours", {}) or {}
    return int(q.get("start", 22)), int(q.get("end", 9))


def _agent(key: str) -> dict:
    return ((_load().get("agents") or {}).get(key)) or {}


def on(agent: str, feature: str | None = None) -> bool:
    """True when the agent is turned on (and, if given, that feature too). No settings file = everything on."""
    s = _load()
    if not s:
        return True
    a = (s.get("agents") or {}).get(agent)
    if a is None:
        return True                      # an agent the settings file doesn't mention stays as it was
    if not a.get("enabled", True):
        return False
    if feature is None:
        return True
    return bool((a.get("features") or {}).get(feature, True))


def personal(agent: str, key: str, default=None):
    """An agent's personal detail from setup (e.g. the fantasy team name). Blank -> default."""
    v = (_agent(agent).get("personal") or {}).get(key)
    if v in (None, "", [], {}):
        return default if default is not None else ""
    return v


def enabled_agents() -> list[str]:
    s = _load()
    keys = list((s.get("agents") or {}).keys()) if s else list(catalog().get("agents", {}).keys())
    return [k for k in keys if on(k)]


def hermes_home() -> Path:
    """Where Hermes (the assistant's brain) keeps its files: HERMES_HOME if set, %LOCALAPPDATA%\\hermes on
    Windows, otherwise ~/.hermes."""
    if os.environ.get("HERMES_HOME"):
        return Path(os.environ["HERMES_HOME"]).expanduser()
    if sys.platform == "win32" and os.environ.get("LOCALAPPDATA"):
        return Path(os.environ["LOCALAPPDATA"]) / "hermes"
    return Path.home() / ".hermes"


def is_mac() -> bool:
    return sys.platform == "darwin"


def is_windows() -> bool:
    return sys.platform == "win32"


def ads_businesses() -> dict:
    """{"main": {"name": ..., "sells": ...}, "brand": {...}} from the Ads Strategist's setup answers
    ("Sunny Candles - hand-poured soy candles"). Accounts left blank are left out."""
    out = {}
    for key, field in (("main", "main_business"), ("brand", "brand_business")):
        raw = (personal("ads_strategist", field, "") or "").strip()
        if not raw:
            continue
        name, _, sells = raw.replace(" — ", " - ").partition(" - ")
        out[key] = {"name": name.strip(), "sells": sells.strip()}
    return out


def ads_name(key: str) -> str:
    return (ads_businesses().get(key) or {}).get("name") or ("Main account" if key == "main" else "Second account")


class _AdsNames:
    """Acts like {"main": "<business>", "brand": "<business>"} but always reads the current settings."""
    def get(self, key, default=None):
        b = ads_businesses().get(key)
        return b["name"] if b and b.get("name") else (default if default is not None else ads_name(key))

    def __getitem__(self, key):
        return self.get(key)

    def items(self):
        return [(k, self.get(k)) for k in ("main", "brand") if k in ads_businesses()] or [("main", ads_name("main"))]

    def keys(self):
        return [k for k, _ in self.items()]


ADS_NAMES = _AdsNames()


# Florida Department of Revenue county numbers (used by the Real Estate Analyst's tax-roll property hunt).
FL_COUNTY_NO = {
    "alachua": "11", "baker": "12", "bay": "13", "bradford": "14", "brevard": "15", "broward": "16", "calhoun": "17",
    "charlotte": "18", "citrus": "19", "clay": "20", "collier": "21", "columbia": "22", "miami-dade": "23",
    "desoto": "24", "dixie": "25", "duval": "26", "escambia": "27", "flagler": "28", "franklin": "29", "gadsden": "30",
    "gilchrist": "31", "glades": "32", "gulf": "33", "hamilton": "34", "hardee": "35", "hendry": "36",
    "hernando": "37", "highlands": "38", "hillsborough": "39", "holmes": "40", "indian river": "41", "jackson": "42",
    "jefferson": "43", "lafayette": "44", "lake": "45", "lee": "46", "leon": "47", "levy": "48", "liberty": "49",
    "madison": "50", "manatee": "51", "marion": "52", "martin": "53", "monroe": "54", "nassau": "55",
    "okaloosa": "56", "okeechobee": "57", "orange": "58", "osceola": "59", "palm beach": "60", "pasco": "61",
    "pinellas": "62", "polk": "63", "putnam": "64", "st. johns": "65", "st. lucie": "66", "santa rosa": "67",
    "sarasota": "68", "seminole": "69", "sumter": "70", "suwannee": "71", "taylor": "72", "union": "73",
    "volusia": "74", "wakulla": "75", "walton": "76", "washington": "77",
}


def re_counties() -> list[str]:
    """The Real Estate Analyst's counties from setup, in priority order, lower-case ("orange", "seminole")."""
    v = personal("real_estate_analyst", "counties", [])
    names = [x.strip().lower().replace(" county", "") for x in (v.split(",") if isinstance(v, str) else v) if str(x).strip()]
    fix = {"dade": "miami-dade", "saint johns": "st. johns", "st johns": "st. johns", "saint lucie": "st. lucie",
           "st lucie": "st. lucie", "de soto": "desoto"}
    return [fix.get(n, n) for n in names]


def fl_counties() -> list[tuple[str, str]]:
    """[(county number, Name), ...] for the property hunt — only Florida counties it knows."""
    return [(FL_COUNTY_NO[c], c.title()) for c in re_counties() if c in FL_COUNTY_NO]


def county_rank() -> dict:
    """{"orange": 1, "seminole": 1, "lake": 2, ...} — the first two counties are top priority."""
    return {c: (1 if i < 2 else 2 if i < 4 else 3) for i, c in enumerate(re_counties())}


def county_points() -> dict:
    pts = [25, 25, 15, 12, 8]
    return {c: (pts[i] if i < len(pts) else 5) for i, c in enumerate(re_counties())}


def open_path(path, reveal: bool = False) -> None:
    """Opens a file, folder or web address with the computer's default app (Mac, Windows or Linux).
    reveal=True shows the file in Finder / File Explorer instead of opening it."""
    import subprocess
    p = str(path)
    if sys.platform == "darwin":
        subprocess.Popen(["open", "-R", p] if reveal else ["open", p])
    elif sys.platform == "win32":
        if reveal:
            subprocess.Popen(["explorer", "/select,", p])
        else:
            os.startfile(p)  # noqa: S606 (Windows only)
    else:
        subprocess.Popen(["xdg-open", str(Path(p).parent) if reveal else p])

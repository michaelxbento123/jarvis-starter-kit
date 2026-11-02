"""__OWNER__'s decision log — every approve / reject / skip he makes on the dashboard, with what it was about
and his reason when he gave one. Agents check it before suggesting anything, so a rejected idea is never
suggested again. File: data/decisions.jsonl (one decision per line, kept forever)."""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOG = ROOT / "data" / "decisions.jsonl"


def record(area: str, decision: str, about: str, reason: str = "", key: str = "", **extra) -> None:
    """area: leads / video / calendar / email / ads ... ; decision: approved / rejected / skipped ...;
    key: a stable fingerprint of the exact suggestion (so repeats can be caught)."""
    LOG.parent.mkdir(exist_ok=True)
    with open(LOG, "a") as f:
        f.write(json.dumps({"ts": time.strftime("%Y-%m-%d %H:%M:%S"), "area": area, "decision": decision,
                            "about": about[:300], "reason": (reason or "")[:500], "key": key, **extra}, default=str) + "\n")


def all_decisions() -> list[dict]:
    if not LOG.exists():
        return []
    out = []
    for line in LOG.read_text(errors="ignore").splitlines():
        try:
            out.append(json.loads(line))
        except Exception:
            pass
    return out


def was_rejected(key: str) -> dict | None:
    for d in reversed(all_decisions()):
        if d.get("key") == key:
            return d if d.get("decision") in ("rejected", "skipped") else None
    return None


def search(query: str = "", area: str | None = None, limit: int = 40) -> list[dict]:
    words = [w for w in re.findall(r"\w+", (query or "").lower()) if len(w) > 1]
    out = []
    for d in reversed(all_decisions()):
        if area and d.get("area") != area:
            continue
        hay = json.dumps(d, default=str).lower()
        if all(w in hay for w in words):
            out.append(d)
        if len(out) >= limit:
            break
    return out


def leads_key(row, field, new) -> str:
    return f"leads|{row}|{field}|{'' if new is None else str(new).strip().lower()}"

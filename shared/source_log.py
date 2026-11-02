"""Proof that a source was really read: every link the news/search/web tools actually returned or opened is
logged here, and the Market Analyst can only cite links from this log (Oct 21 — it had invented "example.com"
sources). Keeps the last 3 days."""
from __future__ import annotations

import json
import re
import time
from pathlib import Path
from urllib.parse import urlsplit

LOG = Path(__file__).resolve().parent.parent / "data" / "sources_seen.json"
KEEP_S = 3 * 86400


def _key(url: str) -> str:
    try:
        u = urlsplit(str(url).strip())
    except Exception:
        return ""
    if not u.scheme.startswith("http") or not u.netloc:
        return ""
    return (u.netloc.lower().removeprefix("www.") + u.path.rstrip("/")).lower()


def _load() -> dict:
    try:
        return json.loads(LOG.read_text())
    except Exception:
        return {}


def record(urls) -> None:
    now = time.time()
    d = {k: t for k, t in _load().items() if now - t < KEEP_S}
    for u in urls or []:
        k = _key(u)
        if k:
            d[k] = now
    try:
        LOG.parent.mkdir(exist_ok=True)
        tmp = LOG.with_suffix(".tmp")
        tmp.write_text(json.dumps(d))
        tmp.replace(LOG)
    except Exception:
        pass


def urls_in(obj) -> list[str]:
    out = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if isinstance(v, str) and (k in ("url", "link", "final_url") or v.startswith("http")) and v.startswith("http"):
                out.append(v)
            else:
                out += urls_in(v)
    elif isinstance(obj, list):
        for x in obj:
            out += urls_in(x)
    return out


def seen(url: str, hours: float = 48) -> bool:
    k = _key(url)
    t = _load().get(k)
    return bool(k and t and time.time() - t < hours * 3600)


def links_in_text(text: str) -> list[str]:
    return re.findall(r"https?://[^\s,)\]]+", text or "")

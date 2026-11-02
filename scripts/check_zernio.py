#!/usr/bin/env python3
"""Check Jarvis can reach your TikTok + YouTube accounts through Zernio.
    .venv/bin/python scripts/check_zernio.py
"""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from dotenv import load_dotenv
load_dotenv(ROOT / ".env")
from shared.clients import zernio  # noqa: E402

try:
    accts = zernio.accounts()
except zernio.ZernioError as e:
    sys.exit(f"Not connected: {e}")
for plat in ("tiktok", "youtube"):
    a = accts.get(plat)
    if not a:
        print(f"  {plat}: NOT connected in Zernio — connect it in the Zernio dashboard.")
        continue
    line = f"  {plat}: connected as {a.get('username') or a.get('displayName')}"
    if plat == "tiktok":
        try:
            import json as _j
            info = zernio.tiktok_creator_info(a["_id"])
            opts = zernio._find_options(info) or []
            line += f" · can post publicly: {'yes' if 'PUBLIC_TO_EVERYONE' in opts else 'NO'}"
            def _dig(o, key):
                if isinstance(o, dict):
                    for k, v in o.items():
                        if k == key: return v
                        r = _dig(v, key)
                        if r is not None: return r
                return None
            mx = _dig(info, "maxVideoDurationSec")
            if mx:
                line += f" · max video length: {mx}s" + ("  <-- TOO SHORT for our 64s+ videos" if mx < 64 else " (OK)")
            if 'PUBLIC_TO_EVERYONE' not in opts:
                line += "\n    TikTok's reply: " + _j.dumps(info)[:600]
        except zernio.ZernioError as e:
            line += f" · couldn't read TikTok settings: {e}"
    print(line)
print("Done. Ask Jarvis to make a video, then approve it — it posts publicly to TikTok + YouTube.\n(TikTok gives this account no private option, so a 'private test' goes to YouTube only.)")

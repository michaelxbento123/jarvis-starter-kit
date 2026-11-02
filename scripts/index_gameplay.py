#!/usr/bin/env python3
"""Scan your gameplay recordings once so videos skip menus, pauses and
loading screens. Run after adding new recordings to social/gameplay/:

    .venv/bin/python scripts/index_gameplay.py

A 4-hour recording takes a few minutes. Already-scanned files are skipped.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from shared import video_studio as vs  # noqa: E402

files = [p for p in sorted(vs.GAMEPLAY.glob("*")) if p.suffix.lower() in vs.VIDEO_EXT and not vs._is_runner(p)]
if not files:
    sys.exit("No recordings found in social/gameplay/ (the runner_ clips don't need scanning).")
for p in files:
    print(f"Scanning {p.name} ...", flush=True)
    e = vs.scan_gameplay(p)
    still = sum(b - a for a, b in e["static"])
    usable = e["duration"] - still
    print(f"  {e['duration']/60:.0f} min long, {still/60:.1f} min of menus/still screens skipped, "
          f"about {int(usable // 45)} videos' worth of fresh footage.")
print("Done. Videos will now walk through your recordings without repeating footage.")

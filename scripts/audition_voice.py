#!/usr/bin/env python3
"""Hear Jarvis's voice options so you can pick one by ear.

Kokoro (the default engine — free, runs on this Mac):
    .venv/bin/python scripts/audition_voice.py --all          # play every candidate
    .venv/bin/python scripts/audition_voice.py bm_george       # one voice
    .venv/bin/python scripts/audition_voice.py bm_george "Custom line" --speed 1.1

Then put your pick in .env as JARVIS_KOKORO_VOICE=<name> and restart the bridge.

Edge TTS (the old engine) — any name containing "Neural":
    .venv/bin/python scripts/audition_voice.py en-US-ChristopherNeural
"""
from __future__ import annotations

import argparse
import asyncio
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from shared.clients import tts  # noqa: E402

DEFAULT_TEXT = ("Okay, so I checked your inbox. You've got three new emails, "
                "and one of them's from your bank, which looks kind of urgent. "
                "Want me to read it?")

CANDIDATES = [
    "am_owner", "am_fenrir", "am_puck", "am_echo", "am_eric", "am_liam", "am_onyx",
    "bm_george", "bm_fable", "bm_lewis", "bm_daniel",
    "af_heart", "af_bella", "af_nicole", "bf_emma",
]


def play_kokoro(voice: str, text: str, speed: float) -> None:
    path = tts.synthesize_kokoro(text, voice=voice, speed=speed)
    print(f"[{voice}] {text!r}")
    subprocess.run(["afplay", path], check=True)
    Path(path).unlink(missing_ok=True)


async def play_edge(voice: str, text: str) -> None:
    import edge_tts
    path = "/tmp/jarvis_audition.mp3"
    await edge_tts.Communicate(text, voice).save(path)
    print(f"[{voice}] {text!r}")
    subprocess.run(["afplay", path], check=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("voice", nargs="?")
    ap.add_argument("text", nargs="?", default=DEFAULT_TEXT)
    ap.add_argument("--all", action="store_true", help="play every Kokoro candidate")
    ap.add_argument("--speed", type=float, default=1.0)
    a = ap.parse_args()

    if a.voice and "Neural" in a.voice:
        asyncio.run(play_edge(a.voice, a.text))
        return
    if tts._load_kokoro() is None:
        sys.exit("Kokoro isn't set up yet — run: bash scripts/setup_kokoro.sh")
    for v in (CANDIDATES if a.all or not a.voice else [a.voice]):
        play_kokoro(v, a.text, a.speed)


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Times your cloned voice on this Mac in both modes and says which is faster.
    .venv-voice/bin/python scripts/voice_speed_test.py
A "speed" of 1.0x means it makes audio as fast as it plays; Jarvis needs ~1x or better.
"""
import sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "voice_server"))
from clone_model import load_cloned_voice  # noqa: E402

TEXT = "Good evening, sir. You have three new emails, and one of them looks rather urgent."
results = {}
for mode in ("hybrid", "cpu"):
    print(f"\n== {mode}", flush=True)
    m = load_cloned_voice(str(ROOT / "voices" / "my_voice.wav"), mode=mode)
    t = time.time()
    audio = m.generate(TEXT)
    took = time.time() - t
    secs = audio.shape[-1] / m.sr
    results[mode] = secs / took
    print(f"== {mode}: {secs:.1f}s of speech in {took:.1f}s  ->  speed {secs/took:.2f}x", flush=True)
    del m
best = max(results, key=results.get)
print("\nRESULTS:", ", ".join(f"{k} {v:.2f}x" for k, v in results.items()))
print(f"Fastest: {best}. Add JARVIS_CLONE_DEVICE={best} to .env")

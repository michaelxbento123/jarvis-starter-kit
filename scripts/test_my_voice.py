#!/usr/bin/env python3
"""Say a test line in your cloned voice, using the separate .venv-voice.
    .venv-voice/bin/python scripts/test_my_voice.py
    .venv-voice/bin/python scripts/test_my_voice.py "Any line you like" --exaggeration 0.6
"""
import argparse, os, subprocess, sys, tempfile, time, wave
from pathlib import Path
import numpy as np, torch
from chatterbox.tts import ChatterboxTTS

ROOT = Path(__file__).resolve().parents[1]
ap = argparse.ArgumentParser()
ap.add_argument("text", nargs="?", default="Good morning, sir. You have three new emails, and one of them looks rather urgent. Shall I read it to you?")
ap.add_argument("--exaggeration", type=float, default=0.5)
ap.add_argument("--cfg", type=float, default=0.5)
ap.add_argument("--ref", default=str(ROOT / "voices" / "my_voice.wav"))
a = ap.parse_args()

sys.path.insert(0, str(ROOT / "voice_server"))
from clone_model import load_cloned_voice  # noqa: E402
m = load_cloned_voice(a.ref, a.exaggeration)
device = m.device
t = time.time()
audio = m.generate(a.text, exaggeration=a.exaggeration, cfg_weight=a.cfg)
print(f"[{device}] generated in {time.time()-t:.1f}s")
pcm = (np.clip(audio.cpu().numpy().reshape(-1), -1, 1) * 32767).astype(np.int16)
out = ROOT / "voices" / "test_output.wav"
with wave.open(str(out), "wb") as w:
    w.setnchannels(1); w.setsampwidth(2); w.setframerate(m.sr); w.writeframes(pcm.tobytes())
print(f"saved {out}")
subprocess.run(["afplay", str(out)])

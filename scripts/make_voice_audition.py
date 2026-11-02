#!/usr/bin/env python3
"""Render audition clips in your cloned voice into voices/audition/.
    .venv-voice/bin/python scripts/make_voice_audition.py
"""
import sys, time, wave
from pathlib import Path
import numpy as np, torch
from chatterbox.tts import ChatterboxTTS

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "voices" / "audition"; OUT.mkdir(parents=True, exist_ok=True)
REF = str(ROOT / "voices" / "my_voice.wav")
LINES = {
  "a": "Good evening, sir. I've had a look at your inbox. There are three new emails, and I'm afraid the one from your bank looks rather urgent. Shall I read it to you?",
  "b": "Right away, sir.",
  "c": "Your Google Ads spent about a hundred and forty dollars yesterday, up roughly twelve percent. Not bad at all, if I may say so.",
}
sys.path.insert(0, str(ROOT / "voice_server"))
from clone_model import load_cloned_voice  # noqa: E402
m = load_cloned_voice(REF, 0.5)
for ex in (0.3, 0.5, 0.7):
    for k, text in LINES.items():
        t = time.time()
        audio = m.generate(text, exaggeration=ex, cfg_weight=0.5)
        pcm = (np.clip(audio.cpu().numpy().reshape(-1), -1, 1) * 32767).astype(np.int16)
        p = OUT / f"clone{int(ex*10)}_{k}.wav"
        with wave.open(str(p), "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(m.sr); w.writeframes(pcm.tobytes())
        print(f"[{m.device}] {p.name} in {time.time()-t:.1f}s", flush=True)
(OUT / "DONE").write_text("ok")
print("Audition clips ready. You can close this window.")

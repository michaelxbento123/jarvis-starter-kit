"""__OWNER__'s own voice for Jarvis — a tiny local speech server around
Chatterbox (open-source voice cloning by Resemble AI).

Runs in its OWN virtualenv (.venv-voice), not Jarvis's .venv, because
Chatterbox pins old versions of torch/numpy/transformers that would break
kokoro-onnx, faster-whisper and openWakeWord. The bridge (shared/clients/
tts.py) starts this automatically when JARVIS_TTS_ENGINE=clone and talks to
it over localhost. If it isn't running or fails, Jarvis falls back to Kokoro.

    POST /speak   {"text": "..."}  ->  audio/wav
    GET  /health                    ->  {"ok": true, ...}

Settings (env vars, read from Jarvis's .env by the bridge):
    JARVIS_CLONE_REFERENCE   path to the voice sample (default voices/my_voice.wav)
    JARVIS_CLONE_PORT        default 8771
    JARVIS_CLONE_EXAGGERATION  0.25 flat ... 0.5 natural ... 0.8 very expressive
    JARVIS_CLONE_CFG         0.3 faster/looser pacing ... 0.5 default ... 0.7 slower/closer to sample
"""
from __future__ import annotations

import io
import json
import os
import sys
import threading
import time
import wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import numpy as np
import torch
from chatterbox.tts import ChatterboxTTS

sys.path.insert(0, str(Path(__file__).resolve().parent))
from clone_model import load_cloned_voice  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
REFERENCE = Path(os.environ.get("JARVIS_CLONE_REFERENCE", ROOT / "voices" / "my_voice.wav"))
if not REFERENCE.is_absolute():
    REFERENCE = ROOT / REFERENCE
PORT = int(os.environ.get("JARVIS_CLONE_PORT", "8771"))
EXAGGERATION = float(os.environ.get("JARVIS_CLONE_EXAGGERATION", "0.5"))
CFG = float(os.environ.get("JARVIS_CLONE_CFG", "0.5"))


def log(msg: str) -> None:
    print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} voice_server: {msg}", flush=True)


def load_model() -> ChatterboxTTS:
    log(f"learning voice from {REFERENCE}")
    return load_cloned_voice(str(REFERENCE), EXAGGERATION, log=log)


MODEL = load_model()
LOCK = threading.Lock()   # one generation at a time on the GPU


def to_wav_bytes(audio: torch.Tensor, sr: int) -> bytes:
    a = audio.detach().cpu().numpy().reshape(-1)
    pcm = (np.clip(a, -1.0, 1.0) * 32767).astype(np.int16)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.tobytes())
    return buf.getvalue()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):  # keep the log quiet
        pass

    def _json(self, code: int, obj: dict) -> None:
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/health":
            self._json(200, {"ok": True, "reference": str(REFERENCE), "sr": MODEL.sr})
        else:
            self._json(404, {"error": "not found"})

    def do_POST(self):
        if self.path != "/speak":
            self._json(404, {"error": "not found"})
            return
        try:
            n = int(self.headers.get("Content-Length", "0"))
            text = (json.loads(self.rfile.read(n) or b"{}").get("text") or "").strip()
            if not text:
                self._json(400, {"error": "text is required"})
                return
            t = time.time()
            with LOCK, torch.inference_mode():
                audio = MODEL.generate(text, exaggeration=EXAGGERATION, cfg_weight=CFG)
            body = to_wav_bytes(audio, MODEL.sr)
            log(f"{len(text)} chars in {time.time() - t:.1f}s")
            self.send_response(200)
            self.send_header("Content-Type", "audio/wav")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except Exception as e:
            log(f"generation failed: {e!r}")
            self._json(500, {"error": str(e)})


if __name__ == "__main__":
    if not REFERENCE.exists():
        sys.exit(f"Voice sample not found: {REFERENCE}")
    log(f"listening on 127.0.0.1:{PORT}")
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()

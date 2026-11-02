"""Transcribes short voice-command audio to text — the other half of the
"say Jarvis, then speak" flow. Wake-word detection and mic capture happen
in the Electron main process (Porcupine needs native mic access there);
this only handles turning the resulting audio clip into text, same
Python-does-the-heavy-lifting split as shared/clients/tts.py.

Runs fully local/offline (faster-whisper, CPU) — no audio ever leaves the
machine, matching Porcupine's own on-device design. Model loads lazily and
stays cached in memory after first use so repeat wake-word triggers don't
pay the load cost again.
"""
from __future__ import annotations

import os

from faster_whisper import WhisperModel

# base.en measured ~3x faster than small.en live (0.44s vs 1.48s on a
# short "what is three plus three" clip) with an identical, correct
# transcription — part of chasing down a live report of "6 plus 6" taking
# 7 full seconds end to end. Raise back to small.en/medium.en via env if
# accuracy on longer or noisier commands turns out to need it.
DEFAULT_MODEL_SIZE = "base.en"

_model: WhisperModel | None = None


def _get_model() -> WhisperModel:
    global _model
    if _model is None:
        size = os.environ.get("JARVIS_STT_MODEL", DEFAULT_MODEL_SIZE)
        _model = WhisperModel(size, device="cpu", compute_type="int8")
    return _model


def transcribe(audio_path: str) -> str:
    segments, _info = _get_model().transcribe(audio_path, beam_size=5)
    return " ".join(segment.text.strip() for segment in segments).strip()

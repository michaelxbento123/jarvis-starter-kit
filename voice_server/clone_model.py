"""Loads Chatterbox with __OWNER__'s voice in a way that works on Apple Silicon.

Two Mac GPU (MPS) limits in Chatterbox, both "Output channels > 65536 not
supported at the MPS device": learning the voice (audio resampling) and the
final audio decoder (HiFi-GAN) on longer sentences. So:

  hybrid (default on Macs) — the text-to-speech-token model (T3, the slow
      step-by-step part) runs on the GPU; learning the voice and the audio
      decoder (S3Gen) run on the CPU, where they're fine.
  cpu — everything on the CPU.

Set JARVIS_CLONE_DEVICE=cpu or =hybrid to force one. scripts/voice_speed_test.py
times both on this Mac.
"""
from __future__ import annotations

import os

import torch
from chatterbox.tts import ChatterboxTTS


def _to_hybrid(model: ChatterboxTTS) -> None:
    model.t3.to("mps")
    model.conds.t3 = model.conds.t3.to(device="mps")   # conds.gen stays on CPU with s3gen
    model.device = "mps"                               # text tokens + emotion go to the GPU
    cpu_inference = model.s3gen.inference

    def s3gen_on_cpu(speech_tokens, ref_dict, **kw):
        return cpu_inference(speech_tokens=speech_tokens.to("cpu"), ref_dict=ref_dict, **kw)

    model.s3gen.inference = s3gen_on_cpu


def load_cloned_voice(reference: str, exaggeration: float = 0.5, log=print,
                      mode: str | None = None) -> ChatterboxTTS:
    model = ChatterboxTTS.from_pretrained(device="cpu")
    model.prepare_conditionals(str(reference), exaggeration=exaggeration)
    mode = (mode or os.environ.get("JARVIS_CLONE_DEVICE", "hybrid")).lower()
    if mode != "cpu" and torch.backends.mps.is_available():
        try:
            _to_hybrid(model)
            model.generate("Very good, sir. I'll see to it right away.", exaggeration=exaggeration)
            log("voice model: speech tokens on the Mac GPU, audio on CPU (hybrid)")
            return model
        except Exception as e:
            log(f"hybrid GPU mode didn't work ({e!r}); reloading on CPU")
            model = ChatterboxTTS.from_pretrained(device="cpu")
            model.prepare_conditionals(str(reference), exaggeration=exaggeration)
    log("voice model running on CPU")
    return model

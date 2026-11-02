"""Speaks Jarvis's responses out loud — separate from Hermes's own built-in
`text_to_speech` tool, which is model-invoked and so only fires if/when the
local model remembers to call it. This is called deterministically by the
bridge after every turn's final text, so Jarvis actually speaks every time
regardless of what the model decides to do.

Three engines, picked by JARVIS_TTS_ENGINE in .env:

  clone — __OWNER__'s own recorded voice (voices/my_voice.wav) via Chatterbox,
      served by voice_server/chatterbox_server.py in its own .venv-voice
      (see scripts/setup_my_voice.sh). The bridge starts that server itself.
      While it's still loading, or if it fails, replies use Kokoro instead.

  kokoro (default) — Kokoro-82M via kokoro-onnx, running locally on the Mac.
      Free, offline, and far more natural than Edge TTS. Model files live in
      models/kokoro/ (see scripts/setup_kokoro.sh). Voice is
      JARVIS_KOKORO_VOICE (e.g. am_owner, bm_george, af_heart); audition
      them with scripts/audition_voice.py.
  edge — the original free Edge TTS voice (JARVIS_TTS_VOICE).

Kokoro replies are spoken in phrases, pipelined: the first sentence is
synthesized on its own so audio starts fast, and each following phrase is
synthesized while the previous one plays — so there's no long silence up
front and no stop-start reset between every sentence.

Never goes silent because of the engine: if Kokoro isn't installed, its
model files are missing, or a synthesis call fails, it logs a warning and
falls back to Edge TTS for whatever's left to say.
"""
from __future__ import annotations

import asyncio
import logging
import os
import re
import tempfile
import threading
import wave
from pathlib import Path

import subprocess

import edge_tts
import httpx

logger = logging.getLogger(__name__)

DEFAULT_VOICE = "en-US-ChristopherNeural"   # Edge TTS
DEFAULT_KOKORO_VOICE = "bm_george"
_PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_KOKORO_DIR = _PROJECT_ROOT / "models" / "kokoro"

# Lets another thread (specifically wakeword.py's audio callback, which
# runs on its own thread, not the event loop) know playback is in
# progress and kill it — the mechanism behind barge-in ("Hey Jarvis"
# interrupting Jarvis mid-sentence). Process.kill() is a plain os.kill()
# under the hood, not event-loop-bound, so calling it from another thread
# is safe. _speaking stays set for the whole reply (including the tiny gaps
# between phrases), and _stop_requested tells the phrase loop not to start
# the next phrase after a barge-in.
_current_proc: asyncio.subprocess.Process | None = None
_speaking = threading.Event()
_stop_requested = threading.Event()

_kokoro = None
_kokoro_failed = False
_kokoro_lock = threading.Lock()


def _voice() -> str:
    return os.environ.get("JARVIS_TTS_VOICE", DEFAULT_VOICE)


def _engine() -> str:
    return os.environ.get("JARVIS_TTS_ENGINE", "kokoro").strip().lower()


def _kokoro_voice() -> str:
    return os.environ.get("JARVIS_KOKORO_VOICE", DEFAULT_KOKORO_VOICE).strip()


def _kokoro_speed() -> float:
    try:
        return float(os.environ.get("JARVIS_KOKORO_SPEED", "1.0"))
    except ValueError:
        return 1.0


def _kokoro_lang(voice: str) -> str:
    # Kokoro voice names start with a/b for American/British English.
    return "en-gb" if voice.startswith("b") else "en-us"


def _load_kokoro():
    """Lazy-load the Kokoro model once (~1-2s). Returns None if unavailable."""
    global _kokoro, _kokoro_failed
    if _kokoro is not None or _kokoro_failed:
        return _kokoro
    with _kokoro_lock:
        if _kokoro is not None or _kokoro_failed:
            return _kokoro
        model_dir = Path(os.environ.get("JARVIS_KOKORO_DIR", DEFAULT_KOKORO_DIR))
        model = model_dir / "kokoro-v1.0.onnx"
        voices = model_dir / "voices-v1.0.bin"
        try:
            from kokoro_onnx import Kokoro
            if not model.exists() or not voices.exists():
                raise FileNotFoundError(f"Kokoro model files not found in {model_dir}")
            _kokoro = Kokoro(str(model), str(voices))
        except Exception:
            _kokoro_failed = True
            logger.warning("Kokoro TTS unavailable — falling back to Edge TTS. "
                           "Run scripts/setup_kokoro.sh to install it.", exc_info=True)
        return _kokoro


# --- Cloned voice (Chatterbox server) ----------------------------------------

_clone_proc: subprocess.Popen | None = None


def _clone_url() -> str:
    return f"http://127.0.0.1:{os.environ.get('JARVIS_CLONE_PORT', '8771')}"


def _clone_ready() -> bool:
    try:
        return httpx.get(_clone_url() + "/health", timeout=0.5).status_code == 200
    except Exception:
        return False


def start_clone_server() -> None:
    """Launch voice_server/chatterbox_server.py in .venv-voice if it isn't
    already running. Model load takes ~20-60s; Kokoro covers replies until then."""
    global _clone_proc
    if _clone_ready() or (_clone_proc is not None and _clone_proc.poll() is None):
        return
    py = _PROJECT_ROOT / ".venv-voice" / "bin" / "python"
    server = _PROJECT_ROOT / "voice_server" / "chatterbox_server.py"
    if not py.exists():
        logger.warning("JARVIS_TTS_ENGINE=clone but .venv-voice is missing — "
                       "run scripts/setup_my_voice.sh. Using Kokoro meanwhile.")
        return
    log_dir = _PROJECT_ROOT / "logs"
    log_dir.mkdir(exist_ok=True)
    log = open(log_dir / "voice_server.log", "a")
    _clone_proc = subprocess.Popen([str(py), str(server)], cwd=str(_PROJECT_ROOT),
                                   stdout=log, stderr=subprocess.STDOUT,
                                   env=os.environ.copy(), start_new_session=True)
    logger.info("started cloned-voice server (pid %s)", _clone_proc.pid)


def synthesize_clone(text: str) -> str:
    """Blocking — run in a thread. Returns a temp .wav path."""
    resp = httpx.post(_clone_url() + "/speak", json={"text": text}, timeout=120)
    resp.raise_for_status()
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
        f.write(resp.content)
        return f.name


def warm_up() -> None:
    """Optional: load models ahead of the first reply."""
    engine = _engine()
    if engine == "clone":
        start_clone_server()
    if engine in ("kokoro", "clone"):
        _load_kokoro()   # also the fallback while the cloned voice loads


# --- Phrase splitting ---------------------------------------------------------

_SENTENCE_END = re.compile(r"(?<=[.!?…])[\"')\]]*\s+|\n+")
_MAX_PHRASE_CHARS = 280


def split_for_speech(text: str) -> list[str]:
    """First sentence alone (so audio starts fast), then sentences grouped
    into phrases of up to ~280 characters so the voice keeps its flow
    across sentence boundaries instead of resetting on every one."""
    sentences = [s.strip() for s in _SENTENCE_END.split(text) if s and s.strip()]
    if not sentences:
        return []
    chunks = [sentences[0]]
    buf = ""
    for s in sentences[1:]:
        if buf and len(buf) + 1 + len(s) > _MAX_PHRASE_CHARS:
            chunks.append(buf)
            buf = s
        else:
            buf = f"{buf} {s}" if buf else s
    if buf:
        chunks.append(buf)
    return chunks


# --- Synthesis ----------------------------------------------------------------

def _write_wav(samples, sample_rate: int) -> str:
    import numpy as np
    pcm = (np.clip(samples, -1.0, 1.0) * 32767).astype(np.int16)
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
        path = f.name
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sample_rate)
        w.writeframes(pcm.tobytes())
    return path


def _resolve_voice(k, spec: str):
    """A plain name ("bm_george") or a blend ("bm_george:0.5,bm_fable:0.5")
    — blending two voices often sounds more natural than either alone."""
    if "," not in spec and ":" not in spec:
        return spec
    style, total = None, 0.0
    for part in spec.split(","):
        name, _, w = part.strip().partition(":")
        weight = float(w) if w else 1.0
        v = k.get_voice_style(name.strip()) * weight
        style = v if style is None else style + v
        total += weight
    return style / total


def synthesize_kokoro(text: str, voice: str | None = None, speed: float | None = None) -> str:
    """Blocking — run in a thread. Returns a temp .wav path."""
    k = _load_kokoro()
    if k is None:
        raise RuntimeError("Kokoro not available")
    voice = voice or _kokoro_voice()
    samples, sample_rate = k.create(
        text, voice=_resolve_voice(k, voice), speed=speed or _kokoro_speed(),
        lang=_kokoro_lang(voice),
    )
    return _write_wav(samples, sample_rate)


async def synthesize_edge(text: str) -> str:
    with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as f:
        path = f.name
    communicate = edge_tts.Communicate(text, _voice())
    await communicate.save(path)
    return path


async def synthesize(text: str) -> str:
    """Whole text -> one audio file, with the configured engine."""
    if _engine() == "kokoro" and _load_kokoro() is not None:
        try:
            return await asyncio.to_thread(synthesize_kokoro, text)
        except Exception:
            logger.warning("Kokoro synthesis failed — using Edge TTS", exc_info=True)
    return await synthesize_edge(text)


# --- Playback -----------------------------------------------------------------

class _SoundDevicePlayer:
    """Windows/Linux playback (no afplay there): decode with the bundled ffmpeg, play with sounddevice.
    Looks like a process to the rest of this module (wait() / kill())."""

    def __init__(self, path: str):
        self.path = path

    async def run(self):
        await asyncio.to_thread(self._play)

    def _play(self):
        import numpy as np
        import sounddevice as sd
        src = self.path
        if not src.lower().endswith(".wav"):
            import imageio_ffmpeg
            wav = src + ".wav"
            subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error", "-i", src, wav], check=True)
            src = wav
        with wave.open(src, "rb") as w:
            data = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)
            if w.getnchannels() > 1:
                data = data.reshape(-1, w.getnchannels())
            sd.play(data, w.getframerate())
            sd.wait()
        if src != self.path:
            try:
                os.unlink(src)
            except OSError:
                pass

    async def wait(self):
        await self.run()

    def kill(self):
        try:
            import sounddevice as sd
            sd.stop()
        except Exception:
            pass


async def play(path: str) -> None:
    global _current_proc
    import sys as _sys
    if _sys.platform == "darwin":
        proc = await asyncio.create_subprocess_exec("afplay", path)
    else:
        proc = _SoundDevicePlayer(path)
    _current_proc = proc
    try:
        await proc.wait()
    finally:
        if _current_proc is proc:
            _current_proc = None
        try:
            os.unlink(path)
        except FileNotFoundError:
            pass


def _discard(task: asyncio.Future | None) -> None:
    """Clean up the temp file of a phrase that was synthesized but never played."""
    if task is None:
        return

    def _cleanup(t: asyncio.Future) -> None:
        if not t.cancelled() and t.exception() is None:
            try:
                os.unlink(t.result())
            except (FileNotFoundError, TypeError):
                pass
    task.add_done_callback(_cleanup)


async def _fallback_say(text: str, skip_kokoro: bool) -> None:
    if _stop_requested.is_set():
        return
    if not skip_kokoro and _load_kokoro() is not None:
        try:
            await play(await asyncio.to_thread(synthesize_kokoro, text))
            return
        except Exception:
            logger.warning("Kokoro fallback failed — using Edge TTS", exc_info=True)
    await play(await synthesize_edge(text))


async def _speak_pipelined(chunks: list[str], synth) -> None:
    """Synthesize phrase N+1 while phrase N plays."""
    pending = asyncio.ensure_future(asyncio.to_thread(synth, chunks[0]))
    for i in range(len(chunks)):
        try:
            path = await pending
        except Exception:
            logger.warning("%s failed mid-reply — finishing with a fallback voice",
                           synth.__name__, exc_info=True)
            await _fallback_say(" ".join(chunks[i:]), skip_kokoro=synth is synthesize_kokoro)
            return
        pending = None
        if i + 1 < len(chunks):
            pending = asyncio.ensure_future(asyncio.to_thread(synth, chunks[i + 1]))
        if _stop_requested.is_set():
            os.unlink(path)
            _discard(pending)
            return
        await play(path)
        if _stop_requested.is_set():
            _discard(pending)
            return


async def speak(text: str) -> None:
    # Spoken replies can be switched off via .env (JARVIS_VOICE_ENABLED=false).
    if os.environ.get("JARVIS_VOICE_ENABLED", "true").lower() == "false":
        return
    text = text.strip()
    if not text:
        return
    _stop_requested.clear()
    _speaking.set()
    try:
        engine = _engine()
        synth = None
        if engine == "clone":
            if _clone_ready():
                synth = synthesize_clone
            else:
                start_clone_server()   # no-op if it's already starting
        if synth is None and engine in ("kokoro", "clone") and _load_kokoro() is not None:
            synth = synthesize_kokoro
        chunks = split_for_speech(text) if synth else []
        if chunks:
            await _speak_pipelined(chunks, synth)
            return
        await play(await synthesize_edge(text))
    finally:
        _speaking.clear()


def is_speaking() -> bool:
    return _speaking.is_set()


def stop() -> None:
    """Best-effort kill of in-progress playback. Called from a non-event-loop
    thread (wakeword.py's audio callback) so this must not touch asyncio
    machinery beyond the process handle itself."""
    _stop_requested.set()
    proc = _current_proc
    if proc is not None:
        try:
            proc.kill()
        except ProcessLookupError:
            pass

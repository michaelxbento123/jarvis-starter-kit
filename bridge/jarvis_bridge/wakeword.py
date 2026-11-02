"""Always-on "Hey Jarvis" wake-word listening + command capture, running
entirely in the bridge process rather than Electron — openWakeWord has no
Node/Electron bindings, and Python already does the ML heavy lifting for
TTS/STT in this project (shared/clients/tts.py, shared/clients/stt.py), so
this keeps the same pattern. It also means voice activation works as a
true background service, independent of whether the Electron window is
even open.

Free forever (Apache 2.0, no account/key needed) — this replaced an
earlier Picovoice Porcupine-based design after discovering Picovoice
discontinued its free tier (June 30, 2026) and moved to enterprise-only
pricing (~$899/mo+).

Trigger phrase is "Hey Jarvis" (openWakeWord's pretrained model), not bare
"Jarvis" — a custom "Jarvis"-only model would need real training data.

Mic access requires the one-time macOS permission grant (System Settings
-> Privacy & Security -> Microphone) — see scripts/mic_permission_test.py,
which must be run from a real interactive Terminal window since a
permission dialog can't be shown/answered from an automated process.

VAD here is a simple energy-based silence detector, not a proper voice
activity model — good enough for "say Hey Jarvis, say a short command,
stop talking" but can misfire in loud rooms.

After Jarvis actually says something back, a short follow-up window opens
(FOLLOWUP_WINDOW_SECONDS) where the next thing you say doesn't need "Hey
Jarvis" again — real back-and-forth instead of the wake word before every
sentence. Only opens after a turn that produced real speech; an abandoned
capture (nothing said) or a failed transcription does not get one.

Capture state lives on the instance (guarded by _state_lock), not as
closure locals in _run — a dedicated watchdog thread needs to be able to
force-reset it independent of the audio callback thread. This was added
after a live hang: the chunk-counted 15s capture cap only ever fires from
inside the sounddevice callback, so if that callback thread ever stalls
(observed live — no exception, no crash, callback just stopped being
invoked), the capture-state machine gets stuck in "listening" forever with
nothing able to recover it. The watchdog is a wall-clock backstop that
doesn't depend on the callback thread running at all.
"""
from __future__ import annotations

import asyncio
from pathlib import Path
import json
import logging
import os
import tempfile
import threading
import time
import wave

import numpy as np
try:
    import sounddevice as sd
except Exception:          # Starter Kit: no audio library on this computer - the assistant still works by typing
    sd = None
try:
    from openwakeword.model import Model
except Exception:          # Starter Kit: the wake-word add-on isn't available on every computer/Python version
    Model = None           # start() then logs a warning and the assistant still works by typing

from bridge.jarvis_bridge import voice_turn, ws
from shared.clients import stt

logger = logging.getLogger(__name__)

SAMPLE_RATE = 16000
CHUNK_SAMPLES = 1280  # 80ms at 16kHz — openWakeWord's expected frame size
DETECTION_THRESHOLD = float(os.environ.get("JARVIS_WAKEWORD_THRESHOLD", 0.5))
SILENCE_RMS_THRESHOLD = float(os.environ.get("JARVIS_VAD_SILENCE_RMS", 600))
MIN_SPEECH_CHUNKS = 4  # ~320ms
# Was dropped to 8 (~640ms) purely to shave latency off a "6 plus 6 took
# 7 seconds" complaint. Reported live afterward as "It doesn't let me
# pause at all without cutting me off" — 640ms is shorter than an
# ordinary word-finding pause, so the trade-off actively broke normal
# speech, not just an edge case. ~1.6s gives real room to pause
# mid-sentence without inviting back the original multi-second stall.
SILENCE_STOP_CHUNKS = int(os.environ.get("JARVIS_VAD_SILENCE_STOP_CHUNKS", 20))
MAX_CAPTURE_CHUNKS = 190  # ~15s soft cap (chunk-counted, inside the audio callback)
NO_SPEECH_TIMEOUT_CHUNKS = 50  # ~4s of nothing but silence after the wake word
CAPTURE_WATCHDOG_SECONDS = 20  # wall-clock hard cap, independent of the audio thread
WATCHDOG_POLL_SECONDS = 2
# How long Jarvis keeps listening for a follow-up after speaking, with no
# wake word needed — real back-and-forth conversation instead of "Hey
# Jarvis" before every single sentence. Only opens after a turn where he
# actually said something; an abandoned/empty capture doesn't get one.
FOLLOWUP_WINDOW_SECONDS = float(os.environ.get("JARVIS_FOLLOWUP_WINDOW_SECONDS", 7))


def _rms(chunk: np.ndarray) -> float:
    return float(np.sqrt(np.mean(chunk.astype(np.float64) ** 2)))


def _write_wav(chunks: list[np.ndarray]) -> str:
    audio = np.concatenate(chunks)
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
        path = f.name
    with wave.open(path, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(audio.tobytes())
    return path


class WakeWordListener:
    def __init__(self, loop: asyncio.AbstractEventLoop):
        self._loop = loop
        self._model = Model(wakeword_models=["hey_jarvis"])
        self._stop_event = threading.Event()
        self._busy = threading.Event()
        self._thread: threading.Thread | None = None
        self._watchdog_thread: threading.Thread | None = None

        self._state_lock = threading.Lock()
        self._capturing = False
        self._captured_chunks: list[np.ndarray] = []
        self._silence_count = 0
        self._chunks_since_wake = 0
        self._heard_speech = False
        self._capture_started_at: float | None = None
        self._last_callback_at = time.monotonic()
        self._stream_dead_logged = False
        self._awaiting_followup = False
        self._followup_deadline: float | None = None

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, daemon=True, name="wakeword-listener")
        self._thread.start()
        self._watchdog_thread = threading.Thread(
            target=self._watchdog_loop, daemon=True, name="wakeword-watchdog"
        )
        self._watchdog_thread.start()

    def stop(self) -> None:
        self._stop_event.set()

    def _run(self) -> None:
        def audio_callback(indata, _frames, _time_info, status) -> None:
            self._last_callback_at = time.monotonic()
            if status:
                # PortAudio's own error/overflow flags — the most direct
                # signal available for diagnosing a stalled/degraded input
                # stream. Was previously logged at DEBUG (invisible even
                # with basicConfig(INFO)), which hid this during the first
                # round of stall reports.
                logger.warning("sounddevice status flag: %s", status)
            chunk = indata[:, 0].copy()

            reason = None
            chunks: list[np.ndarray] = []
            followup_expired = False
            with self._state_lock:
                if self._capturing:
                    # An active capture must always keep receiving audio,
                    # even though _busy is also set right now — _busy is set
                    # in the very same instant capturing starts, so gating
                    # on it here (as an earlier version did) meant every
                    # frame after the wake word itself was silently dropped
                    # and the capture could never finish on its own. This
                    # was the actual root cause of every stall observed
                    # live, not just a synthetic-testing artifact.
                    self._captured_chunks.append(chunk)
                    self._chunks_since_wake += 1
                    if _rms(chunk) >= SILENCE_RMS_THRESHOLD:
                        self._heard_speech = True
                        self._silence_count = 0
                    else:
                        self._silence_count += 1

                    if not self._heard_speech and self._chunks_since_wake >= NO_SPEECH_TIMEOUT_CHUNKS:
                        reason = "no_speech"
                    elif (
                        self._heard_speech
                        and len(self._captured_chunks) >= MIN_SPEECH_CHUNKS
                        and self._silence_count >= SILENCE_STOP_CHUNKS
                    ):
                        reason = "silence"
                    elif len(self._captured_chunks) >= MAX_CAPTURE_CHUNKS:
                        reason = "max_duration"

                    if reason is not None:
                        self._capturing = False
                        self._capture_started_at = None
                        chunks, self._captured_chunks = self._captured_chunks, []

                elif self._awaiting_followup:
                    # Post-turn grace window: the user can just keep
                    # talking without saying "Hey Jarvis" again. Starts a
                    # real capture the instant we hear anything, using
                    # THIS chunk as the first one rather than discarding it
                    # while "noticing" speech started.
                    if time.monotonic() >= (self._followup_deadline or 0):
                        self._awaiting_followup = False
                        self._followup_deadline = None
                        followup_expired = True
                    elif _rms(chunk) >= SILENCE_RMS_THRESHOLD:
                        self._awaiting_followup = False
                        self._followup_deadline = None
                        self._capturing = True
                        self._busy.set()
                        self._captured_chunks = [chunk]
                        self._silence_count = 0
                        self._chunks_since_wake = 1
                        self._heard_speech = True
                        self._capture_started_at = time.monotonic()
                        self._emit_mode("listening")

                elif not self._busy.is_set():
                    # Not currently capturing, and not still processing/
                    # speaking a previous turn — safe to scan for the wake
                    # word. While busy (turn in progress after a capture
                    # already finished), audio is correctly ignored here,
                    # same intent as before, just no longer misapplied to
                    # the in-progress capture itself.
                    predict_started = time.monotonic()
                    scores = self._model.predict(chunk)
                    predict_ms = (time.monotonic() - predict_started) * 1000
                    if predict_ms > 150:
                        # A single 80ms chunk should score in a few ms.
                        # Consistently slow predict() calls would explain
                        # PortAudio buffer overrun -> stalled stream.
                        logger.warning("wakeword: predict() took %.0fms (chunk=80ms)", predict_ms)
                    if scores.get("hey_jarvis", 0.0) >= DETECTION_THRESHOLD:
                        self._capturing = True
                        self._busy.set()
                        self._captured_chunks = []
                        self._silence_count = 0
                        self._chunks_since_wake = 0
                        self._heard_speech = False
                        self._capture_started_at = time.monotonic()
                        self._emit_mode("listening")

            if reason is not None:
                self._finish_capture(chunks, reason)
            if followup_expired:
                self._emit_mode("idle")

        logger.info('wakeword: listening for "Hey Jarvis"')
        with sd.InputStream(
            samplerate=SAMPLE_RATE,
            channels=1,
            dtype="int16",
            blocksize=CHUNK_SAMPLES,
            callback=audio_callback,
        ):
            self._stop_event.wait()

    def _watchdog_loop(self) -> None:
        while not self._stop_event.wait(WATCHDOG_POLL_SECONDS):
            stuck = False
            with self._state_lock:
                started = self._capture_started_at
                if started is not None and (time.monotonic() - started) > CAPTURE_WATCHDOG_SECONDS:
                    stuck = True
                    self._capturing = False
                    self._captured_chunks = []
                    self._capture_started_at = None
            if stuck:
                logger.warning(
                    "wakeword: capture watchdog fired after %ss — audio callback appears "
                    "stalled, forcing reset",
                    CAPTURE_WATCHDOG_SECONDS,
                )
                self._emit_mode("idle")
                self._release()

            # General liveness check, independent of whether a capture is
            # active — proves whether the PortAudio callback has stopped
            # firing at all (stream truly dead) vs. is still running but
            # just never detecting anything (e.g. wrong device, bad
            # threshold). Only logged once per outage to avoid spamming.
            since_last = time.monotonic() - self._last_callback_at
            if since_last > CAPTURE_WATCHDOG_SECONDS:
                if not self._stream_dead_logged:
                    logger.warning(
                        "wakeword: no audio callback invocation in %.0fs — input stream "
                        "appears dead, not just a stuck capture",
                        since_last,
                    )
                    self._stream_dead_logged = True
            else:
                self._stream_dead_logged = False

    def _emit_mode(self, mode: str) -> None:
        asyncio.run_coroutine_threadsafe(ws.broadcast_mode(mode), self._loop)

    def _finish_capture(self, chunks: list[np.ndarray], reason: str) -> None:
        if reason == "no_speech" or len(chunks) < MIN_SPEECH_CHUNKS:
            self._emit_mode("idle")
            self._release()
            return
        asyncio.run_coroutine_threadsafe(self._handle_command(chunks), self._loop)

    async def _handle_command(self, chunks: list[np.ndarray]) -> None:
        said_something = False
        try:
            path = _write_wav(chunks)
            try:
                text = await asyncio.to_thread(stt.transcribe, path)
            except Exception:
                logger.exception("wakeword: transcription failed")
                await ws.broadcast_mode("idle")
                return
            finally:
                os.unlink(path)

            text = text.strip()
            if text:
                # Stays "busy" (mic input ignored) through the whole turn,
                # including Jarvis's own spoken reply — otherwise the mic
                # picks up his own TTS output and/or the model's still-hot
                # score from the wake phrase, re-triggering another capture
                # before this one has even finished responding.
                await voice_turn.run_turn(text)
                said_something = True
            else:
                await ws.broadcast_mode("idle")
        finally:
            self._release(enter_followup=said_something)

    def _release(self, enter_followup: bool = False) -> None:
        # busy.clear() and (re-)arming the follow-up window happen under
        # the same lock acquisition so the audio callback never observes a
        # torn state where busy is already false but awaiting_followup
        # hasn't been set yet — that gap would make it briefly fall through
        # to wake-word scanning instead of waiting for the follow-up, i.e.
        # requiring "Hey Jarvis" again for a follow-up that should be free.
        with self._state_lock:
            # Clears the model's internal streaming buffers so a lingering
            # elevated "hey jarvis" score from the just-finished utterance
            # can't immediately re-fire the instant busy is cleared.
            self._model.reset()
            self._busy.clear()
            if enter_followup:
                self._awaiting_followup = True
                self._followup_deadline = time.monotonic() + FOLLOWUP_WINDOW_SECONDS
            else:
                self._awaiting_followup = False
                self._followup_deadline = None
        if enter_followup:
            # Lets the user just keep talking — the orb staying in
            # "listening" is the only cue that this window is open.
            self._emit_mode("listening")


_listener: WakeWordListener | None = None
_PREF = Path(__file__).resolve().parents[2] / "data" / "mic.json"


def saved_on() -> bool:
    """__OWNER__'s mic switch on the dashboard (defaults to on)."""
    try:
        return bool(json.loads(_PREF.read_text()).get("on", True))
    except Exception:
        return True


def is_on() -> bool:
    return bool(_listener and _listener._thread and _listener._thread.is_alive() and not _listener._stop_event.is_set())


def start(loop: asyncio.AbstractEventLoop) -> None:
    global _listener
    if is_on():
        return
    if Model is None or sd is None:
        logger.warning("wakeword: the wake-word or audio add-on isn't installed on this computer - "
                       "type to the assistant instead (run setup with Python 3.12 to add it)")
        return
    try:
        _listener = WakeWordListener(loop)
        _listener.start()
    except Exception:
        _listener = None
        logger.exception("wakeword: failed to start listener")


def stop() -> None:
    """Closes the microphone completely (the Mac's orange mic light goes off)."""
    global _listener
    if _listener:
        _listener.stop()
    _listener = None


def set_on(on: bool, loop: asyncio.AbstractEventLoop) -> bool:
    try:
        _PREF.parent.mkdir(exist_ok=True)
        _PREF.write_text(json.dumps({"on": bool(on)}))
    except Exception:
        pass
    if on:
        start(loop)
    else:
        stop()
    return is_on()

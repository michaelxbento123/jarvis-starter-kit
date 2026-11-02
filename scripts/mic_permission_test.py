#!/usr/bin/env python3
"""One-off script to trigger macOS's microphone permission dialog for the
project's Python interpreter, run from a real interactive Terminal window
(not an automated tool call, which can't answer a system permission
dialog). Run this once, click Allow when prompted, then the wake-word
listener's mic access should work going forward.
"""
import sounddevice as sd

print("Requesting 2 seconds of microphone access...")
print("If macOS shows a permission dialog, click Allow.")
sd.rec(int(2 * 16000), samplerate=16000, channels=1, dtype="int16")
sd.wait()
print("Done — if no dialog appeared and this printed cleanly, permission is already granted.")

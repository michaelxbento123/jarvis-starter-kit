#!/bin/bash
# One-time setup so Jarvis speaks in your own recorded voice (Chatterbox).
# Run from Terminal:   bash ~/Downloads/Jarvis/scripts/setup_my_voice.sh
# Uses its own .venv-voice so it can't break Jarvis's main .venv.
set -e
cd "$(dirname "$0")/.."
PY=/opt/homebrew/opt/python@3.11/bin/python3.11
[ -x "$PY" ] || PY=python3.11
[ -d .venv-voice ] || "$PY" -m venv .venv-voice
.venv-voice/bin/python -m pip install --upgrade pip
.venv-voice/bin/python -m pip install chatterbox-tts "setuptools<81"   # Chatterbox's watermark library still needs pkg_resources, removed in setuptools 81+
echo
echo "Downloading the voice model (first run only, a couple of GB) and testing your voice..."
.venv-voice/bin/python scripts/test_my_voice.py

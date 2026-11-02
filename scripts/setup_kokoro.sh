#!/bin/bash
# One-time setup for Jarvis's Kokoro voice. Run from the Jarvis folder:
#   bash scripts/setup_kokoro.sh
set -e
cd "$(dirname "$0")/.."
.venv/bin/python -m pip install "kokoro-onnx>=0.4" "numpy>=2.0"
mkdir -p models/kokoro
B=https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0
[ -f models/kokoro/kokoro-v1.0.onnx ] || curl -L -o models/kokoro/kokoro-v1.0.onnx "$B/kokoro-v1.0.onnx"
[ -f models/kokoro/voices-v1.0.bin ]  || curl -L -o models/kokoro/voices-v1.0.bin  "$B/voices-v1.0.bin"
echo "Kokoro ready. Audition voices: .venv/bin/python scripts/audition_voice.py --all"

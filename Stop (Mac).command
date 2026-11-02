#!/bin/bash
# Double-click to stop your assistant completely.
cd "$(dirname "$0")"
pkill -f "uvicorn bridge.jarvis_bridge.app" 2>/dev/null
pkill -f "$PWD/.venv/bin/hermes gateway" 2>/dev/null
pkill -f "$PWD/ui/node_modules" 2>/dev/null
echo "Stopped."
sleep 2

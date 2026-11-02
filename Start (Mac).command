#!/bin/bash
# Double-click to start your assistant: the brain (Hermes), the bridge (voice, alerts, schedules) and the dashboard
# window. Running it again restarts everything cleanly. Leave this window open while you use the assistant.
cd "$(dirname "$0")"
export HERMES_HOME="${HERMES_HOME:-$HOME/.hermes}"
if [ ! -x .venv/bin/hermes ] || [ ! -f kit/settings.json ]; then
  echo "Setup hasn't been run yet. Double-click \"Setup (Mac).command\" first."
  read -r -p "Press Enter to close."; exit 1
fi
mkdir -p logs "$HERMES_HOME/scripts"
cp scripts/hermes/*.py "$HERMES_HOME/scripts/" 2>/dev/null

# phone version of the dashboard - rebuilt only when the screens changed
if [ ! -f ui/dist/index.html ] || [ -n "$(find ui/src ui/index.html ui/public -newer ui/dist/index.html -print -quit 2>/dev/null)" ]; then
  echo "Updating the phone version of the dashboard (about 20 seconds)..."
  (cd ui && npx vite build --logLevel error) || echo "Couldn't update the phone dashboard (the computer window still works)."
fi
# share it privately with your own devices through Tailscale, if that feature is on and Tailscale is installed
if .venv/bin/python -c "import sys; from shared import kit; sys.exit(0 if kit.on('jarvis','phone_app') else 1)" 2>/dev/null; then
  for c in /usr/local/bin/tailscale /opt/homebrew/bin/tailscale "$(command -v tailscale 2>/dev/null)"; do
    if [ -n "$c" ] && [ -x "$c" ]; then ( "$c" serve --bg 8765 >> logs/tailscale.log 2>&1 & ); break; fi
  done
fi

echo "Starting the assistant..."
pkill -f "uvicorn bridge.jarvis_bridge.app" 2>/dev/null
pkill -f "$PWD/.venv/bin/hermes gateway" 2>/dev/null
sleep 1
nohup "$PWD/.venv/bin/hermes" gateway run --replace >> logs/hermes.log 2>&1 &
sleep 6
nohup .venv/bin/uvicorn bridge.jarvis_bridge.app:app --host 127.0.0.1 --port 8765 >> logs/bridge.log 2>> logs/bridge.error.log &

echo "Waiting for it to come up..."
ok_b=""; ok_h=""
for i in $(seq 1 40); do
  curl -s -o /dev/null http://127.0.0.1:8765/docs && ok_b=1
  curl -s -o /dev/null http://127.0.0.1:8642/ && ok_h=1
  [ -n "$ok_b" ] && [ -n "$ok_h" ] && break
  sleep 2
done
[ -z "$ok_h" ] && { echo "The brain (Hermes) didn't start. Last lines of its log:"; tail -15 logs/hermes.log; read -r -p "Press Enter to close."; exit 1; }
[ -z "$ok_b" ] && { echo "The bridge didn't start. Last lines of its log:"; tail -15 logs/bridge.error.log; read -r -p "Press Enter to close."; exit 1; }
echo "Your assistant is running. Opening the window... (leave this window open while you use it)"
cd ui && npm run electron:dev

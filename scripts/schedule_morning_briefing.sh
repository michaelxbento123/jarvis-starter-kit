#!/usr/bin/env bash
# One-time setup: copies the briefing script into ~/.hermes/scripts/
# (hermes cron --script requires it live there as a real file — it
# explicitly rejects symlinks that resolve outside that directory as a
# path-traversal risk, which a symlink back into this repo trips) and
# registers the cron job. Safe to re-run — both steps are idempotent.
# NOTE: if you edit scripts/hermes/morning_briefing.py, re-run this
# script to pick up the change — the copy under ~/.hermes/scripts/ is
# what actually executes, not this repo's version.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
mkdir -p "$HOME/.hermes/scripts"
cp "$REPO_ROOT/scripts/hermes/morning_briefing.py" "$HOME/.hermes/scripts/morning_briefing.py"
echo "Copied morning_briefing.py -> ~/.hermes/scripts/"

cd "$REPO_ROOT"
./.venv/bin/hermes cron create "0 8 * * *" \
  --name "Jarvis morning briefing" \
  --script morning_briefing.py \
  --no-agent \
  --deliver local

echo
echo "Scheduled. Check it with: ./.venv/bin/hermes cron list"
echo "Test it right now with:   ./.venv/bin/hermes cron run \"Jarvis morning briefing\""

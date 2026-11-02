#!/usr/bin/env bash
# Sets up Jarvis's scheduled jobs (safe to re-run — it skips jobs that exist):
#   - Morning briefing: every day at 8:00am (email, ads, deals)
#   - Weekly deal digest: Mondays at 8:30am (Real Estate Analyst)
#   - Video drafts: 3 made back to back from 6:00am (Social Media Manager), done well before 9am.
#     Approved videos post at 9am, 1pm and 6pm (JARVIS_POST_SLOTS in .env).
#   - 8:00-8:55 every agent briefs Jarvis; your briefing with Jarvis is at 9:00 (Mondays include the deal digest).
#   - Weekly summary: Sundays at 6:00pm (Documentor)
# Re-run after editing scripts/hermes/*.py to copy the new versions in.
set -euo pipefail
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"
mkdir -p "$HOME/.hermes/scripts"
cp scripts/hermes/*.py "$HOME/.hermes/scripts/"
EXISTING="$(./.venv/bin/hermes cron list 2>/dev/null || true)"
add() {  # name, schedule, script
  if echo "$EXISTING" | grep -q "$1"; then echo "Already scheduled: $1"; return; fi
  ./.venv/bin/hermes cron create "$2" --name "$1" --script "$3" --no-agent --deliver local
  echo "Scheduled: $1 ($2)"
}
add "Jarvis morning briefing" "0 8 * * *" morning_briefing.py
add "Jarvis video drafts" "${JARVIS_VIDEO_TIMES:-0 6 * * *}" daily_video.py
add "Jarvis weekly summary" "0 18 * * 0" weekly_summary.py
add "Jarvis monthly owner reports" "0 10 1 * *" monthly_owner_reports.py
add "Jarvis weekly ads deep dive" "0 10 * * 5" weekly_ads_deep_dive.py
add "Jarvis market study" "30 16 * * 1-5" market_study.py
add "Jarvis property hunt" "30 6 * * 1" property_scan.py
echo; ./.venv/bin/hermes cron list || true

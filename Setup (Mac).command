#!/bin/bash
# Double-click to set up (or change) your assistant on a Mac. Safe to run again any time.
cd "$(dirname "$0")"
PY=""
for c in python3.12 python3.11 python3.13 python3; do
  if command -v "$c" >/dev/null 2>&1; then
    v=$("$c" -c 'import sys; print(sys.version_info[0]*100+sys.version_info[1])' 2>/dev/null)
    if [ -n "$v" ] && [ "$v" -ge 311 ] && [ "$v" -le 313 ]; then PY="$c"; break; fi
  fi
done
if [ -z "$PY" ]; then
  echo "Python 3.11, 3.12 or 3.13 is needed. Install it from python.org (see the SETUP GUIDE), then double-click this again."
  read -r -p "Press Enter to close."
  exit 1
fi
"$PY" kit/setup.py
read -r -p "Press Enter to close this window."

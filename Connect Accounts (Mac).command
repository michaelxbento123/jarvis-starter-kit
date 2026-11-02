#!/bin/bash
# Double-click to connect Gmail, iCloud (mail + calendar), Outlook or Google Ads (after Setup).
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ]; then echo "Run \"Setup (Mac).command\" first."; read -r -p "Press Enter to close."; exit 1; fi
.venv/bin/python kit/connect.py
read -r -p "Press Enter to close this window."

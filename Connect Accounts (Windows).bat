@echo off
rem Double-click to connect Gmail, iCloud (mail + calendar), Outlook or Google Ads (after Setup).
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Run "Setup (Windows).bat" first.
  pause
  exit /b 1
)
.venv\Scripts\python.exe kit\connect.py
pause

@echo off
rem Double-click to set up (or change) your assistant on Windows. Safe to run again any time.
cd /d "%~dp0"
set "PY="
for %%V in (3.12 3.11 3.13) do (
  if not defined PY (
    py -%%V -c "import sys" >nul 2>&1 && set "PY=py -%%V"
  )
)
if not defined PY (
  python -c "import sys; sys.exit(0 if (3,11)<=sys.version_info[:2]<(3,14) else 1)" >nul 2>&1 && set "PY=python"
)
if not defined PY (
  echo Python 3.11, 3.12 or 3.13 is needed. Install it from python.org ^(see the SETUP GUIDE^), then double-click this again.
  pause
  exit /b 1
)
%PY% kit\setup.py
pause

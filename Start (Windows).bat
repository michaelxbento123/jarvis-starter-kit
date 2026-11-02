@echo off
rem Double-click to start your assistant: the brain (Hermes), the bridge (voice, alerts, schedules) and the
rem dashboard window. Running it again restarts everything cleanly. Leave this window open while you use it.
cd /d "%~dp0"
if not defined HERMES_HOME set "HERMES_HOME=%LOCALAPPDATA%\hermes"
if not exist ".venv\Scripts\hermes.exe" goto nosetup
if not exist "kit\settings.json" goto nosetup
if not exist logs mkdir logs
if not exist "%HERMES_HOME%\scripts" mkdir "%HERMES_HOME%\scripts"
copy /Y "scripts\hermes\*.py" "%HERMES_HOME%\scripts\" >nul

rem stop any earlier copy that is still running
taskkill /FI "WINDOWTITLE eq Assistant brain*" /T /F >nul 2>&1
taskkill /FI "WINDOWTITLE eq Assistant bridge*" /T /F >nul 2>&1

rem phone version of the dashboard (built once; rebuilt by deleting ui\dist)
if not exist "ui\dist\index.html" (
  echo Building the phone version of the dashboard ^(about 20 seconds^)...
  pushd ui
  call npx vite build --logLevel error
  popd
)
rem share it privately with your own devices through Tailscale, if that feature is on and Tailscale is installed
.venv\Scripts\python.exe -c "import sys; from shared import kit; sys.exit(0 if kit.on('jarvis','phone_app') else 1)" >nul 2>&1 && (
  where tailscale >nul 2>&1 && start "" /min tailscale serve --bg 8765
)

echo Starting the assistant...
start "Assistant brain" /min cmd /c ".venv\Scripts\hermes.exe gateway run --replace >> logs\hermes.log 2>&1"
timeout /t 6 /nobreak >nul
start "Assistant bridge" /min cmd /c ".venv\Scripts\uvicorn.exe bridge.jarvis_bridge.app:app --host 127.0.0.1 --port 8765 >> logs\bridge.log 2>> logs\bridge.error.log"

echo Waiting for it to come up...
powershell -NoProfile -Command "$ok=$false; for($i=0;$i -lt 40;$i++){ try { Invoke-WebRequest -UseBasicParsing http://127.0.0.1:8765/docs -TimeoutSec 2 | Out-Null; Invoke-WebRequest -UseBasicParsing http://127.0.0.1:8642/ -TimeoutSec 2 -ErrorAction SilentlyContinue | Out-Null; $ok=$true; break } catch { Start-Sleep 2 } }; if(-not $ok){ exit 1 }"
if errorlevel 1 (
  echo The assistant didn't start. Last lines of its logs:
  powershell -NoProfile -Command "Get-Content logs\hermes.log -Tail 10 -ErrorAction SilentlyContinue; Get-Content logs\bridge.error.log -Tail 10 -ErrorAction SilentlyContinue"
  pause
  exit /b 1
)
echo Your assistant is running. Opening the window... ^(leave this window open while you use it^)
cd ui
call npm run electron:dev
exit /b 0

:nosetup
echo Setup hasn't been run yet. Double-click "Setup (Windows).bat" first.
pause
exit /b 1

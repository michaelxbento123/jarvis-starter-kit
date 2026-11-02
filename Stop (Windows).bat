@echo off
rem Double-click to stop your assistant completely (only the programs started from this folder).
cd /d "%~dp0"
taskkill /FI "WINDOWTITLE eq Assistant brain*" /T /F >nul 2>&1
taskkill /FI "WINDOWTITLE eq Assistant bridge*" /T /F >nul 2>&1
powershell -NoProfile -Command "$k=(Get-Location).Path; Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -and $_.CommandLine -like ('*' + $k + '*') -and $_.CommandLine -notlike '*Stop (Windows).bat*' -and $_.ProcessId -ne $PID } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"
echo Stopped.
timeout /t 2 >nul

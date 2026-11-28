@echo off
setlocal
cd /d "%~dp0"
title Taikry-Movies VIP-AI Downloader Pro - Ultimate Cinema and Short Drama Engine

echo =====================================================================
echo  Taikry-Movies VIP-AI Downloader Pro
echo  Hongguo, DramaBox, iQIYI, WeTV, KissKH VIP
echo  Local Web UI: http://127.0.0.1:8899
echo =====================================================================
echo  [*] Starting Local Server on http://127.0.0.1:8899 ...
echo.

:: Free port 8899 if an old process is still holding it
powershell -NoProfile -ExecutionPolicy Bypass -Command "Get-NetTCPConnection -LocalPort 8899 -ErrorAction SilentlyContinue | ForEach-Object { Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue }" >nul 2>&1

:: Launch browser in background after 2 seconds
start "" cmd /c "ping 127.0.0.1 -n 3 >nul & start http://127.0.0.1:8899"

:: Run server with virtual environment Python
if exist "%~dp0.venv\Scripts\python.exe" (
    "%~dp0.venv\Scripts\python.exe" server.py
) else if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" server.py
) else (
    py -3 server.py 2>nul || python server.py
)

if %errorlevel% neq 0 (
    echo.
    echo [!] Server exited with error code %errorlevel%.
    pause
)

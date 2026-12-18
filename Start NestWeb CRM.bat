@echo off
rem Double-click to start NestWeb CRM on this PC, then use it at http://localhost:8000
title NestWeb CRM
cd /d "%~dp0"

set "PY="
py -3 --version >nul 2>nul && set "PY=py -3"
if not defined PY python --version >nul 2>nul && set "PY=python"
if not defined PY (
  echo Python is not installed. Installing Python 3.12 for you...
  winget install -e --id Python.Python.3.12 --scope user --accept-package-agreements --accept-source-agreements
  echo.
  echo Python is installed. Close this window and double-click "Start NestWeb CRM" again.
  pause
  exit /b
)

if exist ".env" goto haveenv
echo.
echo One-time setup: paste your Sarvam AI key (from dashboard.sarvam.ai, starts with sk_) and press Enter.
echo You can also just press Enter to try the app without voice.
set "KEY="
set /p "KEY=Sarvam API key: "
> ".env" echo SARVAM_API_KEY=%KEY%
>> ".env" echo SEED_DEMO_DATA=0
echo Saved in .env (keep this file private).
:haveenv

if not exist ".venv\Scripts\python.exe" (
  echo First start: installing what the app needs. This takes 2-4 minutes, only once...
  %PY% -m venv .venv || goto fail
  ".venv\Scripts\python.exe" -m pip install --upgrade pip >nul
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto fail
)

echo.
echo NestWeb CRM is starting. Your browser will open http://localhost:8000
echo Keep this window open while you use the app. Close it to stop the app.
echo.
start "" cmd /c "timeout /t 8 >nul & start http://localhost:8000"
".venv\Scripts\python.exe" -m uvicorn app.main:app --host 127.0.0.1 --port 8000
pause
exit /b

:fail
echo.
echo Setup failed. Take a photo or copy the text above and send it to Claude.
pause

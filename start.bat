@echo off
rem ---------------------------------------------------------------
rem  AI House Planner - start the app (Windows)
rem  Opens two windows (API and website) and then the browser.
rem  To stop the app, close those two windows.
rem ---------------------------------------------------------------
setlocal
cd /d "%~dp0"

if not exist "backend\.venv" (
  echo Please run setup.bat first.
  pause
  exit /b 1
)
if not exist "frontend\node_modules" (
  echo Please run setup.bat first.
  pause
  exit /b 1
)
if not exist "backend\data" mkdir backend\data

start "AI House Planner - API (port 8000)" /d "%~dp0backend" cmd /k ".venv\Scripts\python -m uvicorn app.main:app --port 8000"
start "AI House Planner - Website (port 3000)" /d "%~dp0frontend" cmd /k "npm run dev"

echo Starting... the browser will open in a few seconds.
echo The first page load can take up to a minute while the website compiles.
timeout /t 12 /nobreak >nul
start "" http://localhost:3000

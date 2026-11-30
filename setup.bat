@echo off
rem ---------------------------------------------------------------
rem  AI House Planner - one-time setup (Windows)
rem  Installs the Python backend and the web frontend.
rem  Needs: Python 3.11+  and  Node.js 20+
rem ---------------------------------------------------------------
setlocal
cd /d "%~dp0"

where python >nul 2>nul
if errorlevel 1 (
  echo Python 3.11 or newer is required: https://www.python.org/downloads/
  echo Tick "Add python.exe to PATH" during installation, then run this again.
  pause
  exit /b 1
)
where npm >nul 2>nul
if errorlevel 1 (
  echo Node.js 20 or newer is required: https://nodejs.org/
  pause
  exit /b 1
)

echo.
echo [1/3] Setting up the Python backend...
if not exist "backend\.venv" python -m venv backend\.venv
backend\.venv\Scripts\python -m pip install --upgrade pip
backend\.venv\Scripts\python -m pip install -r backend\requirements.txt
if errorlevel 1 goto fail
if not exist "backend\data" mkdir backend\data

echo.
echo [2/3] Optional: the layout model (PyTorch, about 200 MB download).
echo       It makes plan generation about 10%% faster. The app works without it.
choice /c YN /m "Install it now"
if errorlevel 2 goto skiptorch
backend\.venv\Scripts\python -m pip install torch --index-url https://download.pytorch.org/whl/cpu
:skiptorch

echo.
echo [3/3] Installing the web frontend...
cd frontend
call npm install
if errorlevel 1 goto fail
cd ..

echo.
echo Setup complete. Double-click start.bat to run the app.
pause
exit /b 0

:fail
echo.
echo Setup failed. Scroll up to see the error.
pause
exit /b 1

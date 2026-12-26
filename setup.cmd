@echo off
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
set "PY=%USERPROFILE%\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
if not exist "%PY%" set "PY=python"
set "PYTHONPATH=%CD%\.runtime"
"%PY%" -c "import fastapi,uvicorn,psycopg,httpx,openpyxl" 2>nul
if errorlevel 1 (
  if not exist ".venv\Scripts\python.exe" "%PY%" -m venv .venv
  ".venv\Scripts\python.exe" -m pip install -r backend\requirements.txt openpyxl==3.1.5
  if errorlevel 1 goto failed
  set "PY=.venv\Scripts\python.exe"
)
"%PY%" install_desktop.py
if errorlevel 1 goto failed
echo Ready. Double-click the AI icons on your desktop.
pause
exit /b 0
:failed
echo Setup failed. Check Python and desktop access.
pause
exit /b 1

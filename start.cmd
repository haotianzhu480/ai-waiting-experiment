@echo off
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
set "PYTHONNOUSERSITE=1"
set "PYTHONPATH="
set "PY=%USERPROFILE%\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
if not exist "%PY%" set "PY=python"
if exist ".runtime\uvicorn" set "PYTHONPATH=%CD%\.runtime"
"%PY%" -c "import fastapi,uvicorn,psycopg,httpx,openpyxl" 2>nul
if errorlevel 1 (
  if not exist ".venv\Scripts\python.exe" "%PY%" -m venv .venv
  ".venv\Scripts\python.exe" -m pip install -r backend\requirements.txt openpyxl==3.1.5
  if errorlevel 1 goto stop
  set "PY=.venv\Scripts\python.exe"
)
echo [1] Offline demonstration    [2] DeepSeek - billed API
choice /C 12 /M "Choose mode"
if errorlevel 3 goto stop
if errorlevel 2 (
  "%PY%" local.py --live
) else (
  "%PY%" local.py
)
:stop
pause

@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Run START.cmd first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -m app.install_rag
if errorlevel 1 (
  pause
  exit /b 1
)
pause

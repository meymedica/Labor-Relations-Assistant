@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Run START.cmd once before installing local voice support.
  goto fail
)
".venv\Scripts\python.exe" -m pip install -r requirements-voice.txt
if errorlevel 1 goto fail
".venv\Scripts\python.exe" -m app.install_voice
if errorlevel 1 goto fail
pause
exit /b 0
:fail
echo Local voice setup failed. The main app still works.
pause
exit /b 1

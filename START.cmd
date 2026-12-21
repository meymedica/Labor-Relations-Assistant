@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  py -3.12 -m venv .venv
  if errorlevel 1 py -3.11 -m venv .venv
)
if not exist ".venv\Scripts\python.exe" (
  echo Install Python 3.12 x64 with the Windows Python launcher.
  goto fail
)
if not exist ".venv\laborai-rag-2.ok" (
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt
  if errorlevel 1 goto fail
  ".venv\Scripts\python.exe" -m pip check
  if errorlevel 1 goto fail
  echo ok> ".venv\laborai-rag-2.ok"
)
if not exist .env copy .env.example .env >nul
".venv\Scripts\python.exe" -m streamlit run app/agents/app.py --server.address 127.0.0.1
if errorlevel 1 goto fail
exit /b 0
:fail
echo LaborAI did not start. Check the message above.
pause
exit /b 1

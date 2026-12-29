@echo off
setlocal
cd /d "%~dp0..\.."
set "GENERATION_MODE=extract"
set "SEARCH_MODE=local"
set "PYTHONUTF8=1"
if not exist ".venv\Scripts\python.exe" (
  echo Please set up Python 3.11 and run start.py --setup first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -m scripts.evaluate_retrieval
set "result=%errorlevel%"
pause
exit /b %result%

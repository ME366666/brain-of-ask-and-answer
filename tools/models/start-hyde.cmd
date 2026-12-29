@echo off
setlocal
cd /d "%~dp0..\.."
set "HYDE_MODE=qwen"
set "GENERATION_MODE=extract"
set "PYTHONUTF8=1"
".venv\Scripts\python.exe" -c "from backend.app.ai import hyde; hyde.load()"
if errorlevel 1 (
  echo Run python -m scripts.download_hyde first.
  pause
  exit /b 1
)
call "%~dp0start-bge.cmd"

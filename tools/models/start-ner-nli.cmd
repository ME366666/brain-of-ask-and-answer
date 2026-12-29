@echo off
setlocal
cd /d "%~dp0..\.."
set "GENERATION_MODE=extract"
set "HYDE_MODE=off"
set "ENTITY_REVIEW=neural"
set "QA_MAX_OUTPUT_TOKENS=1200"
set "PYTHONUTF8=1"
".venv\Scripts\python.exe" -c "from backend.app.ai import understanding as m; m.load('ner'); m.load('nli')"
if errorlevel 1 (
  echo Install requirements-hyde.txt and run python -m scripts.download_evidence first.
  pause
  exit /b 1
)
call "%~dp0start-bge.cmd"

@echo off
setlocal
cd /d "%~dp0..\.."
set "GENERATION_MODE=extract"
set "ANSWERABILITY_REVIEW=on"
set "PYTHONUTF8=1"
".venv\Scripts\python.exe" -c "from backend.app.ai import answerability, reader; answerability.load_weights(); reader.load()"
if errorlevel 1 (
  echo Check requirements-hyde.txt and run python -m scripts.download_reader
  pause
  exit /b 1
)
call "%~dp0start-sufficiency.cmd"

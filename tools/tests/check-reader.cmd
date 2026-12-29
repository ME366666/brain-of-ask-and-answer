@echo off
setlocal
cd /d "%~dp0..\.."
set "PYTHONUTF8=1"
set "CMRC_BATCH=16"
set "PY=.venv\Scripts\python.exe"
if not exist "data\entity-v16-ranks.json" (
  "%PY%" -m scripts.entity_candidates
  if errorlevel 1 goto failed
)
"%PY%" -m scripts.evaluate_reader
if errorlevel 1 goto failed
echo Report saved in data\reader-v16.md
pause
exit /b 0
:failed
echo Check offline models, CMRC data and ranking cache.
pause
exit /b 1

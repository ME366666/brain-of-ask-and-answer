@echo off
setlocal
cd /d "%~dp0..\.."
set "PYTHONUTF8=1"
set "CMRC_BATCH=4"
set "PY=.venv\Scripts\python.exe"
if not exist "%PY%" (
  echo Install the environment as described in docs.
  pause
  exit /b 1
)
"%PY%" -m scripts.entity_candidates
if errorlevel 1 (
  echo Candidate run failed.
  pause
  exit /b 1
)
"%PY%" -m scripts.evaluate_entity
set "status=%errorlevel%"
pause
exit /b %status%

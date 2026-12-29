@echo off
setlocal
cd /d "%~dp0..\.."
set "PYTHONUTF8=1"
set "PY=.venv\Scripts\python.exe"
for %%v in (4 5 6 7) do (
  set "CMRC_BATCH=%%v"
  echo Evaluating batch %%v
  if not exist "data\entity-v%%v-ranks.json" (
    "%PY%" -m scripts.entity_candidates
    if errorlevel 1 goto failed
  )
  "%PY%" -m scripts.evaluate_semantic
  if errorlevel 1 goto failed
)
echo Reports saved in data
pause
exit /b 0
:failed
echo Check the offline models and CMRC files.
pause
exit /b 1

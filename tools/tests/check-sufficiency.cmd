@echo off
setlocal
cd /d "%~dp0..\.."
set "PYTHONUTF8=1"
set "PY=.venv\Scripts\python.exe"
for %%v in (11 12 13 14 15) do (
  set "CMRC_BATCH=%%v"
  if not exist "data\entity-v%%v-ranks.json" (
    "%PY%" -m scripts.entity_candidates
    if errorlevel 1 goto failed
  )
  "%PY%" -m scripts.evaluate_sufficiency
  if errorlevel 1 goto failed
)
echo Reports saved in data\sufficiency-v*.md
pause
exit /b 0
:failed
echo Check offline models, CMRC data and ranking cache.
pause
exit /b 1

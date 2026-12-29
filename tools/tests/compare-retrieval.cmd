@echo off
setlocal
cd /d "%~dp0..\.."
set "PYTHONUTF8=1"
for %%e in (baseline bge) do (
  set "RETRIEVAL_ENGINE=%%e"
  echo --- %%e ---
  ".venv\Scripts\python.exe" -m scripts.evaluate_retrieval
  if errorlevel 1 exit /b 1
  ".venv\Scripts\python.exe" -m scripts.evaluate_campus
  if errorlevel 1 (
    pause
    exit /b 1
  )
)
pause

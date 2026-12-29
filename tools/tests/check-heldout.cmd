@echo off
setlocal
cd /d "%~dp0..\.."
set "PYTHONUTF8=1"
".venv\Scripts\python.exe" -m scripts.evaluate_heldout
set "result=%errorlevel%"
pause
exit /b %result%

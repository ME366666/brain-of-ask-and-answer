@echo off
setlocal
cd /d "%~dp0..\.."
set "PYTHONUTF8=1"
".venv\Scripts\python.exe" -m scripts.inspect_hyde
if errorlevel 1 pause

@echo off
setlocal
cd /d "%~dp0..\.."
set PYTHONUTF8=1
if exist "runtime\python.exe" (
  "runtime\python.exe" -m scripts.course_admin
) else (
  ".venv\Scripts\python.exe" -m scripts.course_admin
)
pause

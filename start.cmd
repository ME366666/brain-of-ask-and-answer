@echo off
setlocal
cd /d "%~dp0"
set PYTHONUTF8=1
set PYTHONDONTWRITEBYTECODE=1
if exist "runtime\python.exe" (
  "runtime\python.exe" -B -m scripts.course_start %*
  goto result
)
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" -m scripts.course_start %*
  goto result
)
py -3.11 -c "import sys;sys.exit(sys.maxsize < 2**32)" >nul 2>&1
if not errorlevel 1 (
  py -3.11 -m scripts.course_start %*
  goto result
)
python -m scripts.course_start %*
:result
if errorlevel 1 (
  echo Check Python 3.11 x64 and Docker Desktop, then try again.
  pause
  exit /b 1
)
exit /b 0

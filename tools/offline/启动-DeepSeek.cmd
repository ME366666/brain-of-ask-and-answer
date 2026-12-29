@echo off
setlocal
cd /d "%~dp0..\.."
set "PYTHONUTF8=1"
set "PYTHONDONTWRITEBYTECODE=1"
set "QA_PY=.venv\Scripts\python.exe"
if exist "runtime\python.exe" set "QA_PY=runtime\python.exe"
if not exist "%QA_PY%" (
  py -3.11 start.py --setup
  if errorlevel 1 exit /b 1
)
"%QA_PY%" -B agent_start.py --mode deepseek %*
set "rc=%errorlevel%"
if not "%rc%"=="0" if not defined QA_AUTOTEST pause
exit /b %rc%

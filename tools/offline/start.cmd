@echo off
setlocal
cd /d "%~dp0..\.."
if exist "runtime\python.exe" (
  call "%~dp0start-agent.cmd" %*
  exit /b
)
where py >nul 2>nul
if errorlevel 1 goto basic
py -3.11 -c "import sys" >nul 2>nul
if errorlevel 1 goto basic
py -3.11 start.py --offline %*
goto finish
:basic
python start.py --offline %*
:finish
if errorlevel 1 pause

@echo off
setlocal
cd /d "%~dp0"
where py >nul 2>nul
if errorlevel 1 goto basic
py -3.11 -c "import sys" >nul 2>nul
if errorlevel 1 goto basic
py -3.11 start.py %*
goto finish
:basic
python start.py %*
:finish
if errorlevel 1 pause

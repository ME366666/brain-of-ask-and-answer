@echo off
setlocal
cd /d "%~dp0..\.."
set "EVIDENCE_SUFFICIENCY=on"
call "%~dp0start-relevance.cmd"

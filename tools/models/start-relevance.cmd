@echo off
setlocal
cd /d "%~dp0..\.."
set "EVIDENCE_CALIBRATION=on"
call "%~dp0start-ner-nli.cmd"

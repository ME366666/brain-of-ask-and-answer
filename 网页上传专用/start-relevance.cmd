@echo off
setlocal
cd /d "%~dp0"
set "EVIDENCE_CALIBRATION=on"
call start-ner-nli.cmd

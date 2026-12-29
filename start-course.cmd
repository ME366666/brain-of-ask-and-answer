@echo off
setlocal
cd /d "%~dp0"
set PYTHONUTF8=1
set QA_PROFILE=course
if not exist ".env.course" (
  echo First run python -m scripts.course_setup with the folder containing both SQL exports.
  pause
  exit /b 1
)
docker compose --env-file .env.course -f compose.course.yaml up -d --wait || goto failed
".venv\Scripts\python.exe" -m scripts.course_check || goto failed
".venv\Scripts\python.exe" -m scripts.course_admin --if-missing || goto failed
".venv\Scripts\python.exe" -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
exit /b
:failed
pause
exit /b 1

@echo off
setlocal
cd /d "%~dp0..\.."
set "GENERATION_MODE=extract"
set "SEARCH_MODE=local"
set "RETRIEVAL_ENGINE=bge"
set "VECTOR_STORE=sqlite"
set "PYTHONUTF8=1"
if not exist ".venv\Scripts\python.exe" (
  echo See docs for BGE setup.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -c "from backend.app.ai import neural; import jieba; neural.model(neural.ENCODER); neural.model(neural.RERANKER)"
if errorlevel 1 (
  echo Check requirements-bge.txt and run python -m scripts.download_bge
  pause
  exit /b 1
)
echo http://127.0.0.1:8000/
".venv\Scripts\python.exe" -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
if errorlevel 1 pause

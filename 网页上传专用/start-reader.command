#!/bin/zsh
set -eu
cd "$(dirname "$0")"
PY=.venv-mac/bin/python
if [[ ! -x "$PY" ]]; then
  echo '请按 docs/B-阅读器复核.md 创建 .venv-mac 环境。'
  exit 1
fi
export GENERATION_MODE=extract SEARCH_MODE=local RETRIEVAL_ENGINE=bge VECTOR_STORE=sqlite
export HYDE_MODE=off ENTITY_REVIEW=neural QA_MAX_OUTPUT_TOKENS=1200 ANSWERABILITY_REVIEW=on
"$PY" -c 'from backend.app.ai import answerability, reader, understanding, neural; answerability.load_weights(); reader.load(); understanding.load("ner"); understanding.load("nli"); neural.model(neural.ENCODER); neural.model(neural.RERANKER)'
echo '问答页 http://127.0.0.1:8000/   按 Ctrl+C 退出'
exec "$PY" -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000

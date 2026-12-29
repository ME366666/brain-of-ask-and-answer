"""Start the V1.2 Windows demo locally. Import the app only after choosing the mode."""
import argparse
import importlib.util
import os
from pathlib import Path
import socket
import sys
import threading
import time
import urllib.request
import webbrowser

ROOT = Path(__file__).resolve().parent
os.chdir(ROOT)
parser = argparse.ArgumentParser()
parser.add_argument("--mode", choices=["auto", "extract", "deepseek"], default="auto")
parser.add_argument("--port", type=int, default=8102)
parser.add_argument("--fast", action="store_true")
parser.add_argument("--no-browser", action="store_true")
args = parser.parse_args()
os.environ.update(QA_PROFILE="offline", QA_AGENTIC="on", GENERATION_MODE=args.mode, SEARCH_MODE="local",
                  DB_URL="sqlite://data/v12.sqlite3", VECTOR_STORE="sqlite", ENTITY_REVIEW="rules",
                  LANGCHAIN_TRACING_V2="false", LANGSMITH_TRACING="false", EVALUATION_TOKEN="",
                  RETRIEVAL_ENGINE="baseline", HYDE_MODE="off")
models = ROOT/"data/models"
if (not args.fast and all(importlib.util.find_spec(k) for k in ("onnxruntime","tokenizers","jieba"))
    and all(any(models.glob(k+"/*/model*.onnx")) for k in ("bge-small-zh-v1.5","bge-reranker-base"))):
    os.environ["RETRIEVAL_ENGINE"] = "bge"
    if any(models.glob("Qwen2.5-0.5B-Instruct/*/model_q4.onnx")):
        os.environ["HYDE_MODE"] = "qwen"
from backend.app import config
import uvicorn

if config.GENERATION == "deepseek" and not config.API_KEY:
    raise SystemExit("DeepSeek key missing. Run configure-key.cmd or choose offline mode.")
url = f"http://127.0.0.1:{args.port}"
with socket.socket() as s:
    try:
        s.bind(("127.0.0.1",args.port))
    except OSError:
        raise SystemExit("Port in use. Close the other instance or choose --port.")


def open_browser():
    for _ in range(90):
        time.sleep(.5)
        try:
            with urllib.request.urlopen(url+"/api/health", timeout=1) as r:
                if r.status==200:
                    webbrowser.open(url)
                    return
        except OSError:
            pass


if not args.no_browser:
    threading.Thread(target=open_browser,daemon=True).start()
print("V1.2",url,config.GENERATION,config.RETRIEVAL_ENGINE,config.HYDE_MODE,flush=True)
uvicorn.run("backend.app.main:app", host="127.0.0.1", port=args.port)

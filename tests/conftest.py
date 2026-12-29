import os
import importlib.util

# Windows 在 ONNX 推理线程启动后加载 DuckDB 偶发 DLL 初始化失败。
# 有评测依赖时在测试进程启动时载入，基础安装不要求 DuckDB。
if os.name == "nt" and importlib.util.find_spec("duckdb"):
    import duckdb

import pytest
from fastapi.testclient import TestClient
os.environ.update(QA_PROFILE="offline", VECTOR_STORE="sqlite", EVALUATION_TOKEN="", EVALUATION_KBS="fixture", GENERATION_MODE="extract", DB_URL="sqlite://:memory:", SEARCH_MODE="local", TASK1_KB_MAP='{"demo":{"hr":"00000000-0000-4000-8000-000000000001"}}')
from backend.app.main import app

@pytest.fixture(scope="module")
def client():
    with TestClient(app, headers={"Authorization":"Bearer demo-alice"}) as c:
        yield c


@pytest.fixture(autouse=True)
def isolate_corpus(monkeypatch, tmp_path):
    from backend.app import config
    monkeypatch.setattr(config, "LOCAL_CORPUS", tmp_path / "chunks.json")

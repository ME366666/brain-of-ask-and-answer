import os
import pytest
from fastapi.testclient import TestClient
os.environ.update(EVALUATION_TOKEN="", EVALUATION_KBS="fixture", GENERATION_MODE="extract", DB_URL="sqlite://:memory:", SEARCH_MODE="local", TASK1_TOKEN="local-adapter")
from backend.app.main import app

@pytest.fixture(scope="module")
def client():
    with TestClient(app, headers={"Authorization":"Bearer demo-alice"}) as c:
        yield c


@pytest.fixture(autouse=True)
def isolate_corpus(monkeypatch, tmp_path):
    from backend.app import config
    monkeypatch.setattr(config, "LOCAL_CORPUS", tmp_path / "chunks.json")

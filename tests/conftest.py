import os
import pytest
from fastapi.testclient import TestClient
os.environ.update(GENERATION_MODE="extract", DB_URL="sqlite://:memory:", SEARCH_MODE="local", TASK1_TOKEN="local-adapter")
from backend.app.main import app

@pytest.fixture(scope="module")
def client():
    with TestClient(app, headers={"Authorization":"Bearer demo-alice"}) as c:
        yield c

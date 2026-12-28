import asyncio
import json
import subprocess
import sys

import pytest

from backend.app import config
from backend.app.services import knowledge_hub as hub
from backend.app.schemas import SearchOut
from mock.task1 import KB
from scripts.check_hub import check, CheckFailed


def test_offline_handoff():
    process = subprocess.run([sys.executable, "-m", "scripts.check_hub", "--offline"],
                             cwd=config.ROOT, capture_output=True, text=True, timeout=90, check=True)
    result = json.loads(process.stdout)
    assert result["mode"] == "offline"
    assert result["chat"] == "answered" and result["evaluation_variants"] == 2
    assert result["parent"] and result["version"] == 1
    assert result["bm25"] and result["vector"] and result["fused"]


@pytest.mark.parametrize("mapping,known,error", [
    ({}, True, "invalid UUID"),
    ({"demo": {"hr": KB}}, False, "library missing"),
    ({"demo": {"hr": KB}}, True, "no candidates"),
])
def test_preflight_errors(monkeypatch, mapping, known, error):
    import httpx

    def handle(request):
        if request.url.path == "/health":
            return httpx.Response(200, json={"status": "ok"})
        assert request.url.path == "/knowledge/bases"
        return httpx.Response(200, json=[{"id": KB, "name": "sample"}] if known else [])

    async def empty(req):
        return SearchOut(request_id=req.request_id, bm25=[], vector=[])

    monkeypatch.setattr(config, "TASK1_BASES", mapping)
    monkeypatch.setattr(hub, "client", lambda: httpx.AsyncClient(
        transport=httpx.MockTransport(handle), base_url="http://hub.test/"))
    monkeypatch.setattr(hub, "search", empty)
    with pytest.raises(CheckFailed, match=error):
        asyncio.run(check("hr", "test"))

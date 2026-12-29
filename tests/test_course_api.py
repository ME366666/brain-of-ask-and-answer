import asyncio

import httpx
import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from backend.app.common.exception_handler import setup_exceptions
from backend.app.services.course_search import embed
from backend.app import config


def test_token_header_and_reject_ambiguous_identity(client):
    client.headers.pop("Authorization", None)
    try:
        assert client.get("/api/sessions", headers={"token": "demo-alice"}).status_code == 200
        headers = {"token": "demo-alice", "Authorization": "Bearer demo-bob"}
        assert client.get("/api/sessions", headers=headers).status_code == 401
    finally:
        client.headers["Authorization"] = "Bearer demo-alice"


def test_course_json_boundary():
    app = FastAPI()
    setup_exceptions(app)

    @app.get("/api/example")
    async def example(page: int):
        if page == 0:
            raise HTTPException(403, "无权访问")
        if page < 0:
            raise ValueError("private text")
        return {"items": [{"created": "2026-12-28T17:00:00Z", "username": "test", "role": "admin"}],
                "total": 1}

    with TestClient(app) as c:
        data = c.get("/api/example?page=1").json()
        assert data["code"] == "200" and data["data"]["total"] == 1
        item = data["data"]["list"][0]
        assert item["role"] == "ADMIN" and item["created"] == "2026-12-29 01:00:00"
        for value, code in [("0", "403"), ("-1", "500"), ("bad", "500")]:
            response = c.get("/api/example?page=" + value)
            assert response.status_code == 200 and response.json()["code"] == code
            assert "private text" not in response.text


@pytest.mark.parametrize("dim", [512, 1024])
def test_embedding_contract(monkeypatch, dim):
    async def respond(self, url, **kwargs):
        assert kwargs["json"] == {"model": "text-embedding-v4", "dimensions": 1024, "input": ["示例"]}
        return httpx.Response(200, json={"data": [{"embedding": [0.5] * dim}]},
                              request=httpx.Request("POST", url))

    monkeypatch.setattr(config, "EMBED_KEY", "test-only")
    monkeypatch.setattr(httpx.AsyncClient, "post", respond)
    if dim == 512:
        with pytest.raises(ValueError):
            asyncio.run(embed("示例"))
    else:
        assert asyncio.run(embed("示例")).count("0.5") == 1024


def test_course_rerank_and_generation(monkeypatch):
    from backend.app.ai.course_models import rerank
    from backend.app.deepseek import complete, TokenBudget
    from backend.app.schemas import Chunk
    monkeypatch.setattr(config, "DASH_ON", True)
    monkeypatch.setattr(config, "API_KEY", "test-only")
    monkeypatch.setattr(config, "EMBED_KEY", "test-only")
    monkeypatch.setattr(config, "MODEL", "qwen-plus")
    docs = [Chunk(tenant_id="demo", kb_id="207", doc_id="1", chunk_id=str(i),
                  text=t, title="规定", location="第一条") for i, t in enumerate(["年假五天", "年假十天"])]

    async def respond(self, url, **kwargs):
        body = kwargs["json"]
        if url.endswith("/chat/completions"):
            assert body["model"] == "qwen-plus" and body["enable_thinking"] is False
            payload = {"usage": {"total_tokens": 10, "completion_tokens": 2},
                       "choices": [{"message": {"content": "{}"}, "finish_reason": "stop"}]}
        else:
            assert body["model"] == "gte-rerank-v2"
            payload = {"output": {"results": [{"index": 1}, {"index": 0}]}}
        return httpx.Response(200, json=payload, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx.AsyncClient, "post", respond)
    assert asyncio.run(rerank("年假", docs)) == docs[::-1]
    assert asyncio.run(complete("JSON", {}, TokenBudget(), 64)) == "{}"

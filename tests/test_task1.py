import json
import httpx
from fastapi.testclient import TestClient
from backend.app import config
from mock.task1 import app, KB


def test_contract():
    request = json.loads((config.ROOT / "contracts/task1.request.json").read_text(encoding="utf8"))
    expected = json.loads((config.ROOT / "contracts/task1.response.json").read_text(encoding="utf8"))
    with TestClient(app) as c:
        assert c.get("/knowledge/bases").json()[0]["id"] == KB
        assert c.post("/search", params=request).json() == expected
        assert c.post("/search", json=request).status_code == 422
        assert c.post("/search", params={**request, "top_k": 101}).status_code == 422


def test_wire_and_scope(client, monkeypatch):
    monkeypatch.setattr(config, "MODE", "http")
    calls = []

    async def remote(self, url, **kwargs):
        assert str(self.base_url.join(url)).endswith("/search")
        assert set(kwargs) == {"params"} and "authorization" not in self.headers
        params = kwargs["params"]
        assert params["knowledge_base_id"] == KB and params["top_k"] == 5
        data = json.loads((config.ROOT / "contracts/task1.response.json").read_text(encoding="utf8"))
        data["query"] = params["query"]
        for item in data["vector_results"] + data["bm25_results"]:
            item.update(context_text="虚构背景", retrieval_text="禁止引用", score=-0.8, extra=True)
        if calls:
            data["vector_results"][0]["knowledge_base_id"] = "11111111-1111-4111-8111-111111111111"
        calls.append(params)
        return httpx.Response(200, json=data, request=httpx.Request("POST", self.base_url.join(url)))

    monkeypatch.setattr(httpx.AsyncClient, "post", remote)
    body = {"kb_id": "hr", "question": "年假提前几天申请"}
    ok = client.post("/api/chat", json=body).json()
    assert ok["status"] == "answered" and "虚构背景" not in str(ok)
    denied = client.post("/api/chat", json=body).json()
    assert denied["status"] == "unavailable" and not denied["citations"]
    assert len(calls) == 2


def test_parent_and_document_snapshot(client, monkeypatch):
    from backend.app.services import knowledge_hub
    from uuid import uuid4

    child_id, doc_id, parent_id = [str(uuid4()) for _ in range(3)]
    fragment = dict(chunk_id=child_id, knowledge_base_id=KB, document_id=doc_id, title="制度",
                    content="原文", parent_id=parent_id, chunk_type="child", chunk_index=0)
    source = dict(tenant_id="demo", kb_id="hr", doc_id=doc_id, chunk_id=child_id, text="原文")

    async def get(self, url):
        body = {
            "knowledge/chunks/" + child_id: fragment,
            "knowledge/chunks/" + parent_id: dict(fragment, chunk_id=parent_id, chunk_type="parent",
                                                  parent_id=None, content="完整段落"),
            "knowledge/documents/" + doc_id: dict(id=doc_id, knowledge_base_id=KB, version=2,
                                                   status="completed", file_path="private"),
        }[url]
        return httpx.Response(200, json=body, request=httpx.Request("GET", self.base_url.join(url)))

    monkeypatch.setattr(httpx.AsyncClient, "get", get)
    result = client.portal.call(knowledge_hub.source_detail, source)
    assert result["parent_content"] == "完整段落" and result["document_version"] == 2
    assert "file_path" not in result

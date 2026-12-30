from backend.app import config, identity


def test_authorized_union(client, monkeypatch):
    monkeypatch.setattr(config, "AGENTIC", True)
    body = dict(kb_id="__all__", question="年假提前几天申请？ERR-3011 如何处理？", mode="extract")
    result = client.post("/api/chat", json=body).json()
    assert {c["kb_id"] for c in result["citations"]} == {"hr", "enterprise"}, result
    sid = result["session_id"]
    path = f"/api/sessions/{sid}/messages"
    assert client.get(path).json()[0]["result"]["answer"] == result["answer"]
    assert client.get("/api/sessions").json()[0]["kb_id"] == "__all__"
    link = "/api/citations/" + result["request_id"] + "/2?context=true"
    assert client.get(link).json()["kb_id"] == "enterprise"
    assert client.post("/api/chat", json=dict(body, session_id=sid, kb_id="hr")).status_code == 409
    monkeypatch.setattr(identity.DEMO["demo-alice"], "kb_ids", ["hr"])
    assert client.get(path).status_code == client.get(link).status_code == 404
    assert all(c["kb_id"] == "hr" for c in client.post("/api/chat", json=body).json()["citations"])
    monkeypatch.setattr(identity.DEMO["demo-alice"], "kb_ids", [])
    assert client.post("/api/chat", json=body).status_code == 403


def test_restricted_scope(client, monkeypatch):
    monkeypatch.setattr(config, "AGENTIC", True)
    monkeypatch.setattr(config, "GENERATION", "deepseek")
    monkeypatch.setattr(config, "API_KEY", "unused")
    monkeypatch.setattr(config, "online_for", lambda kb: kb != "enterprise")
    body = dict(kb_id="__all__", question="年假提前几天申请？", mode="deepseek")
    assert client.post("/api/chat", json=body).status_code == 409


def test_chat_access_no_catalog(client, monkeypatch):
    actor = identity.DEMO["demo-alice"]
    monkeypatch.setattr(config, "GENERATION", "deepseek")
    monkeypatch.setattr(config, "online_for", lambda kb: kb != "enterprise")
    scope = client.get("/api/chat/access").json()
    assert set(scope) == {"ready", "local_only", "examples"}
    assert scope["ready"] and scope["local_only"] and scope["examples"]
    monkeypatch.setattr(actor, "kb_ids", ["hr"])
    assert not client.get("/api/chat/access").json()["local_only"]
    monkeypatch.setattr(actor, "kb_ids", [])
    assert client.get("/api/chat/access").json() == {"ready": False, "local_only": False, "examples": []}
    assert client.get("/api/chat/access", headers={"Authorization": "Bearer expired"}).status_code == 401


def test_non_agent_chat_searches_every_grant(client, monkeypatch):
    from backend.app import retrieval

    monkeypatch.setattr(config, "AGENTIC", False)
    actor = identity.DEMO["demo-alice"]
    monkeypatch.setattr(actor, "kb_ids", ["fixture", "hr"])
    requested = []
    original = retrieval.retrieve

    async def observed(req):
        requested.append(req.kb_id)
        return await original(req)

    monkeypatch.setattr(retrieval, "retrieve", observed)
    body = dict(kb_id="__all__", question="年假提前几天申请？", mode="extract")
    result = client.post("/api/chat", json=body).json()
    assert set(requested) == {"fixture", "hr"}
    assert result["status"] == "answered", result
    assert "hr" in {c["kb_id"] for c in result["citations"]}
    history = "/api/sessions/" + result["session_id"] + "/messages"
    assert client.get(history).status_code == 200
    monkeypatch.setattr(actor, "kb_ids", ["fixture"])
    assert client.get(history).status_code == 404
    requested.clear()
    client.post("/api/chat", json=body)
    assert set(requested) == {"fixture"}


def test_restricted_documents_do_not_use_online_only_search(client, monkeypatch):
    monkeypatch.setattr(config, "DASH_ON", True)
    monkeypatch.setattr(config, "online_for", lambda kb: kb != "enterprise")
    body = dict(kb_id="__all__", question="年假提前几天申请？")
    assert client.post("/api/chat/stream", json=body).status_code == 409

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

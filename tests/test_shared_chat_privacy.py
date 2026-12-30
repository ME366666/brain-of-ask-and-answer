"""Sharing the same reference material must not share private conversations."""
from backend.app import config, identity


def test_shared_material_private_chat(client, monkeypatch):
    monkeypatch.setattr(config, "AGENTIC", True)
    monkeypatch.setattr(identity.DEMO["demo-bob"], "kb_ids", list(identity.DEMO["demo-alice"].kb_ids))
    other = {"Authorization": "Bearer demo-bob"}
    body = {"question": "年假提前几天申请？", "kb_id": "__all__", "mode": "extract"}
    first = client.post("/api/chat", json=body).json()
    second = client.post("/api/chat", headers=other, json=body).json()
    assert first["status"] == second["status"] == "answered"
    assert first["citations"] == second["citations"]
    assert first["session_id"] != second["session_id"]

    sid, rid = first["session_id"], first["request_id"]
    session = f"/api/sessions/{sid}"
    visible = client.get("/api/sessions", headers=other).json()
    assert sid not in {s["id"] for s in visible}
    for path in (session + "/messages", f"/api/requests/{rid}", f"/api/citations/{rid}/1"):
        assert client.get(path, headers=other).status_code == 404
    assert client.post("/api/chat", headers=other, json=dict(body, session_id=sid)).status_code == 404
    assert client.put(f"/api/requests/{rid}/feedback", headers=other, json={"rating": "down"}).status_code == 404
    assert client.delete(session, headers=other).status_code == 404
    assert client.get(session + "/messages").json()[0]["result"]["answer"] == first["answer"]

"""在禁用演示账号的情况下，联测 JWT、跨轮检索、证据追踪和撤权。"""
from backend.app import accounts, config, retrieval


def test_jwt_followup_trace_and_revocation(client, monkeypatch):
    monkeypatch.setattr(accounts, "ALLOW_DEMO", False)
    monkeypatch.setattr(config, "RETRIEVAL_ENGINE", "baseline")
    assert client.get("/api/knowledge-bases").status_code == 401

    def signup(name):
        body = {"username": name, "password": "offline-test-only"}
        created = client.post("/api/auth/register", json=body)
        assert created.status_code == 201
        login = client.post("/api/auth/login", json=body)
        assert login.status_code == 200
        return created.json()["id"], {"Authorization": "Bearer " + login.json()["access_token"]}

    owner_id, owner = signup("integration-owner")
    reader_id, reader = signup("integration-reader")

    async def promote():
        await accounts.Account.filter(id=owner_id).update(role="admin")

    client.portal.call(promote)
    membership = "/api/knowledge-bases/hr/members/" + reader_id
    assert client.put(membership, headers=owner, json={"permission": "read"}).status_code == 200
    calls = []
    retrieve = retrieval.retrieve

    async def record(req):
        calls.append((req.user_id, req.kb_id, req.query))
        return await retrieve(req)

    monkeypatch.setattr(retrieval, "retrieve", record)
    first = client.post("/api/chat", headers=reader, json={
        "kb_id": "hr", "question": "试用期员工如何申请年假？"
    }).json()
    assert first["status"] == "answered"
    followup = dict(kb_id="hr", session_id=first["session_id"], question="他们要提前几天申请？")
    answer = client.post("/api/chat", headers=reader, json=followup).json()
    assert answer["status"] == "answered" and "5 个工作日" in answer["answer"]
    assert answer["citations"][0]["chunk_id"] == "hr-19"
    assert all((uid, kb) == (reader_id, "hr") for uid, kb, _ in calls)
    assert any("试用期员工" in q and "年假" in q and "提前" in q for _, _, q in calls)
    trace = "/api/requests/" + answer["request_id"]
    assert client.get(trace, headers=reader).json()["trace"] == answer["trace"]
    assert client.delete(membership, headers=owner).status_code == 204
    count = len(calls)
    assert client.post("/api/chat", headers=reader, json=followup).status_code == 403
    assert len(calls) == count
    assert client.get(trace, headers=reader).status_code == 404
    assert client.get("/api/citations/" + answer["request_id"] + "/1", headers=reader).status_code == 404
    assert client.post("/api/auth/logout", headers=reader).status_code == 204
    assert client.get("/api/auth/me", headers=reader).status_code == 401

import secrets
from backend.app import accounts, config


def test_document_lifecycle(client, monkeypatch):
    monkeypatch.setattr(config, "RETRIEVAL_ENGINE", "baseline")
    data = {"username": "docs-admin", "password": "development-only"}
    uid = client.post("/api/auth/register", json=data).json()["id"]

    async def promote():
        await accounts.Account.filter(id=uid).update(role="admin")

    client.portal.call(promote)
    token = client.post("/api/auth/login", json=data).json()["access_token"]
    headers = {"Authorization": "Bearer " + token}
    kb = client.post("/api/knowledge-bases", headers=headers, json={"name": "演示"}).json()["id"]
    url = f"/api/knowledge-bases/{kb}/documents"
    assert client.post(url, headers=headers, files={"file": ("bad.exe", b"x")}).status_code == 415
    res = client.post(url, headers=headers, files={"file": ("规定.txt", "安全培训每年安排三次。".encode())})
    assert res.status_code == 202, res.text
    key = res.json()["id"]
    assert client.get(url, headers=headers).json()["total"] == 1
    assert client.get(url + "/" + key, headers=headers).json()["chunk_count"] == 1
    body = {"kb_id": kb, "question": "安全培训每年安排几次？"}
    reply = client.post("/api/chat", headers=headers, json=body).json()
    assert reply["status"] == "answered", reply
    rid = reply["request_id"]
    assert client.get(f"/api/citations/{rid}/1", headers=headers).status_code == 200
    vote = f"/api/requests/{rid}/feedback"
    assert client.put(vote, json={"rating": "up"}).status_code == 404
    for rating in ("up", "down"):
        assert client.put(vote, json={"rating": rating}, headers=headers).json()["rating"] == rating
        quality_url = url + "/analysis/quality"
        assert client.get(quality_url).status_code in (401,403,404)
        report = client.get(quality_url, headers=headers)
        assert report.status_code == 200 and body["question"] not in report.text
        assert report.json()["total"] == 1 and report.json()["positive"] == int(rating == "up")
        history_url = "/api/sessions/" + reply["session_id"] + "/messages"
        assert client.get(history_url, headers=headers).json()[0]["rating"] == rating
        assert client.get(history_url).status_code == 404
    assert client.delete(url + "/" + key, headers=headers).status_code == 204
    assert client.get(f"/api/citations/{rid}/1", headers=headers).status_code == 404
    history = client.get("/api/sessions/" + reply["session_id"] + "/messages", headers=headers)
    assert "rating" not in history.json()[0]
    assert "三次" not in history.text
    assert client.post("/api/chat", headers=headers, json=body).json()["status"] == "refused"


def test_evaluation_options(client, monkeypatch):
    token = secrets.token_hex(24)
    monkeypatch.setattr(config, "EVALUATION_TOKEN", token)
    monkeypatch.setattr(config, "EVALUATION_KBS", ["hr"])
    for enabled in (True, False):
        data = client.post("/api/evaluation/query", headers={"Authorization": "Bearer " + token},
                           json={"kb_id": "hr", "question": "他们要提前几天申请？",
                                 "previous_question": "试用期员工怎么申请年假？",
                                 "rerank_enabled": enabled, "top_k": 3}).json()
        assert data["rerank_enabled"] == enabled
        assert "年假" in data["attempts"][0]["query"]
        assert len(data["attempts"][0]["retrieved"]) <= 3


def test_claim_counterexamples():
    from backend.app.validation import consistent
    assert not consistent("可以申请", "不得申请")
    assert not consistent("员工先审批再提交", "员工提交后主管审批")
    assert not consistent("试用期员工可申请", "正式员工可申请")
    assert not consistent("提前三天提交", "提前两天提交")


def test_interrupt_and_history(client, monkeypatch):
    from backend.app.services import chat

    async def fail(state, run):
        yield "progress", {"node": "retrieve", "session_id": state["session_id"]}
        raise RuntimeError("private error")

    monkeypatch.setattr(chat, "events", fail)
    body = {"kb_id": "hr", "question": "年假"}
    response = client.post("/api/chat/stream", json=body)
    assert "event: error" in response.text and "private error" not in response.text
    assert "event: done" not in response.text and "event: delta" not in response.text
    sid = client.get("/api/sessions").json()[0]["id"]
    row = client.get(f"/api/sessions/{sid}/messages").json()[0]["result"]
    assert row["status"] == "interrupted" and not row["citations"]
    assert client.get("/api/requests/" + row["request_id"]).json()["status"] == "interrupted"
    assert client.post("/api/chat", json=body).status_code == 503


def test_session_pages(client, monkeypatch):
    from backend.app.identity import DEMO
    monkeypatch.setitem(DEMO, "demo-alice", DEMO["demo-alice"].model_copy(update={"user_id": "page-user"}))
    for i in range(12):
        res = client.post("/api/chat", json={"kb_id": "fixture", "question": f"年假怎么申请？{i}"})
        assert res.status_code == 200
    pages = [client.get(f"/api/sessions?page={p}&size=5").json() for p in range(1, 4)]
    assert list(map(len, pages)) == [5, 5, 2]
    assert len({s["id"] for page in pages for s in page}) == 12

import json
from secrets import token_urlsafe

import httpx
import pytest

from backend.app import config, retrieval
from backend.app.schemas import EvaluationOut, SearchOut
from scripts.import_chunks import install

QUESTION = {"kb_id": "hr", "question": "年假提前几天申请？"}
SAMPLE = {"kb_id": "fixture", "question": "年假如何申请？"}


def chat(client, body=QUESTION):
    r = client.post("/api/chat", json=body)
    assert r.status_code == 200
    return r.json()


def test_new_source_and_scope(client, tmp_path):
    source = tmp_path / "source.json"
    rows = [dict(tenant_id="demo", kb_id=kb, doc_id="D", chunk_id="outside-12",
                 title="安全培训", location="第七节", text="安全培训每年安排" + times + "次。")
            for kb, times in [("hr", "两"), ("fixture", "九")]]
    source.write_text(json.dumps(rows), encoding="utf8")
    assert install(source, False) == 2
    with pytest.raises(FileExistsError):
        install(source, False)
    source.write_text(json.dumps([rows[0], rows[0]]), encoding="utf8")
    with pytest.raises(ValueError):
        install(source, True)
    result = chat(client, dict(kb_id="hr", question="安全培训每年安排几次？"))
    assert result["citations"] == rows[:1] and "九" not in result["answer"]
    assert chat(client)["status"] == "refused"


def test_mock_independent_of_custom_corpus(client, monkeypatch):
    config.LOCAL_CORPUS.write_bytes(b"broken")
    assert chat(client)["status"] == "unavailable"
    monkeypatch.setattr(config, "MODE", "mock")
    assert chat(client)["citations"][0]["chunk_id"] == "hr-19"


@pytest.mark.parametrize("fault", ["none", "request_id", "duplicate", "inconsistent", "timeout", "503"])
def test_real_adapter_boundary(client, monkeypatch, fault):
    monkeypatch.setattr(config, "MODE", "http")

    async def remote(self, url, **kwargs):
        if fault == "timeout":
            raise httpx.ReadTimeout("test")
        data = json.loads((config.ROOT/"contracts/task1.response.json").read_text(encoding="utf8"))
        if fault != "request_id":
            data["request_id"] = kwargs["json"]["request_id"]
        for h in data["vector"] + data["bm25"]:
            h["chunk_id"] = "new-" + h["chunk_id"]
        if fault == "duplicate":
            data["vector"].append(data["vector"][0])
        if fault == "inconsistent":
            data["vector"][0]["text"] = "另一份原文"
        return httpx.Response(503 if fault == "503" else 200, json=data,
                              request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx.AsyncClient, "post", remote)
    result = chat(client)
    if fault == "none":
        assert result["citations"][0]["chunk_id"] == "new-hr-19"
    else:
        assert result["status"] == ("timeout" if fault == "timeout" else "unavailable")
        assert not result["citations"] and result["rounds"] == 1


@pytest.mark.parametrize("success", [1, 2, 3, None])
def test_us18_retries_use_distinct_queries(client, monkeypatch, success):
    queries = []

    async def lookup(req):
        queries.append(req.query)
        if len(queries) == success:
            return retrieval.local_search(req)
        return SearchOut(request_id=req.request_id, bm25=[], vector=[])

    monkeypatch.setattr(retrieval, "retrieve", lookup)
    result = chat(client)
    assert len(set(queries)) == len(queries) == result["rounds"] == (success or 3)
    assert result["status"] == ("answered" if success else "refused")


@pytest.mark.parametrize("question,status", [("年假怎么请", "answered"), ("模拟超时", "timeout"),
                                             ("未知业务", "refused")])
def test_us29_traces(client, question, status):
    result = chat(client, dict(kb_id="hr", question=question))
    url = "/api/requests/" + result["request_id"]
    info = client.get(url).json()
    assert info["status"] == info["cause"] == status
    assert info["trace"] == result["trace"] and info["retries"] == result["rounds"] - 1
    assert not ({"question", "answer", "draft", "citations", "claims"} & info.keys())
    assert client.get(url, headers={"Authorization": "Bearer demo-ops"}).json() == info
    for token in ("demo-other", "demo-bob"):
        assert client.get(url, headers={"Authorization": "Bearer " + token}).status_code == 404


def test_us20_order_and_stream_trace(client):
    response = client.post("/api/chat/stream", json=SAMPLE)
    result = json.loads(response.text.strip().split("data: ")[-1])
    assert result["answer"] == "年假申请分两步。员工提交申请，主管审批。 [1]"
    assert client.get("/api/requests/" + result["request_id"]).json()["status"] == "answered"


def test_evaluation_isolation(client, monkeypatch):
    url = "/api/evaluation/query"
    before = client.get("/api/sessions").json()
    assert client.post(url, json=SAMPLE).status_code == 404
    secret = token_urlsafe()
    monkeypatch.setattr(config, "EVALUATION_TOKEN", secret)
    headers = {"Authorization": "Bearer " + secret}
    assert client.post(url, json=SAMPLE).status_code == 401
    assert client.post(url, json=QUESTION, headers=headers).status_code == 403
    assert client.post("/api/chat", json=SAMPLE, headers=headers).status_code == 401
    for extra in [{"top_k": 21}, {"tenant_id": "other"}, {"session_id": "foreign"}]:
        assert client.post(url, json={**SAMPLE, **extra}, headers=headers).status_code == 422
    for question, status in [("年假如何申请？", "answered"), ("模拟超时", "timeout"),
                              ("年假提前几天申请？", "refused")]:
        result = client.post(url, json=dict(SAMPLE, question=question, top_k=1), headers=headers)
        data = EvaluationOut.model_validate(result.json())
        assert data.status == status and data.token_usage is None
        assert data.latency_ms >= 0 and data.retries == len(data.attempts)-1
        assert all(len(a.retrieved) <= 1 for a in data.attempts)
        assert secret not in result.text
        if status == "answered":
            assert data.citations == data.attempts[-1].contexts
            assert data.attempts[-1].retrieved[0].chunk_id == "sample-1"
            assert data.extract_chars == len(data.answer)
        else:
            assert not data.citations and data.extract_chars == 0
    assert client.get("/api/sessions").json() == before

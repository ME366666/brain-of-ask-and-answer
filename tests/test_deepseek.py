"""隔离的模型契约和状态机测试。禁止真实网络和真实凭证。"""
import json

import httpx
import pytest

from backend.app import config, deepseek, generation, retrieval

QUESTION = {"kb_id": "fixture", "question": "年假如何申请？"}
CLAIM = {"source": 1, "quote": "员工提交申请，主管审批。", "answer": "员工提交申请后由主管审批。"}
GOOD = {"claims": [CLAIM]}


@pytest.fixture
def provider(monkeypatch):
    monkeypatch.setattr(config, "GENERATION", "deepseek")
    monkeypatch.setattr(config, "API_KEY", "unit-test-sentinel")
    monkeypatch.setattr(config, "MODEL", "deepseek-flash")
    monkeypatch.setattr(config, "ROUND_LIMIT", 512)
    monkeypatch.setattr(config, "TOTAL_LIMIT", 8192)
    calls, replies = [], []

    async def post(self, url, **kwargs):
        assert url == "https://api.deepseek.com/chat/completions"
        assert kwargs["headers"]["Authorization"] == "Bearer unit-test-sentinel"
        body = kwargs["json"]
        assert body["model"] == "deepseek-flash"
        assert body["thinking"] == {"type": "disabled"}
        assert body["stream"] is False
        assert body["response_format"] == {"type": "json_object"}
        assert "demo-alice" not in str(body)
        assert "unit-test-sentinel" not in str(body)
        calls.append(body)
        reply = replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        if isinstance(reply, int):
            return httpx.Response(reply, text="sensitive provider details")
        if isinstance(reply, httpx.Response):
            return reply
        return httpx.Response(200, json={
            "usage": {"total_tokens": 250, "completion_tokens": 20},
            "choices": [{"message": {"content": json.dumps(reply, ensure_ascii=False)}, "finish_reason": "stop"}],
        })

    monkeypatch.setattr(deepseek.httpx.AsyncClient, "post", post)
    return calls, replies


def stream(client):
    r = client.post("/api/chat/stream", json=QUESTION)
    assert r.status_code == 200
    assert "unit-test-sentinel" not in r.text and "sensitive provider" not in r.text
    return [(item.splitlines()[0][7:], json.loads(item.splitlines()[1][6:]))
            for item in r.text.strip().split("\n\n")]


def test_accept_after_audit(client, provider):
    calls, replies = provider
    replies.extend([GOOD, {"supported": True}])
    events = stream(client)
    done = events[-1][1]
    assert done["answer"] == CLAIM["answer"] + " [1]"
    assert done["citations"][0]["chunk_id"] == "sample-1"
    assert [c["max_tokens"] for c in calls] == [512, 48]
    assert "".join(x["text"] for k, x in events if k == "delta") == done["answer"]
    assert events[next(i for i, x in enumerate(events) if x[0] == "delta") - 1][1]["node"] == "verify"
    assert "unit-test-sentinel" not in client.get("/api/health").text
    history = client.get("/api/sessions/" + done["session_id"] + "/messages").json()
    assert history[0]["result"] == done


@pytest.mark.parametrize("bad", [
    {"source": 2}, {"quote": "编造的原文"}, {"answer": "提前 19 天提交"},
    {"answer": "审批 [1]"}, {"answer": "   "},
])
def test_bad_evidence_stays_private(client, provider, bad):
    calls, replies = provider
    replies.append({"claims": [{**CLAIM, **bad}]})
    data = stream(client)
    assert not any(k == "delta" for k, _ in data)
    assert data[-1][1]["status"] == "refused" and not data[-1][1]["citations"]
    assert len(calls) == 1


def test_no_answer_on_failed_review(client, provider):
    calls, replies = provider
    replies.extend([GOOD, {"supported": False}])
    data = stream(client)
    assert len(calls) == 2
    assert data[-1][1]["status"] == "refused"
    assert CLAIM["answer"] not in str(data)


@pytest.mark.parametrize(("failure", "expected"), [
    (401, "unavailable"), (402, "unavailable"), (429, "unavailable"), (503, "unavailable"),
    (httpx.ReadTimeout("private"), "timeout"), (httpx.Response(200, text="oops"), "unavailable"),
    (httpx.Response(200, json={"choices": []}), "unavailable"),
    ({"claims": [{"source": 0}]}, "unavailable"),
    (httpx.Response(200, json={"usage": {"total_tokens": 99999, "completion_tokens": 8}}), "budget"),
])
def test_safe_failure(client, provider, failure, expected):
    calls, replies = provider
    replies.append(failure)
    data = stream(client)
    assert data[-1][1]["status"] == expected
    assert len(calls) == 1 and not any(k == "delta" for k, _ in data)


def test_budget_prevents_call(client, provider, monkeypatch):
    monkeypatch.setattr(config, "TOTAL_LIMIT", 8)
    assert stream(client)[-1][1]["status"] == "budget"
    assert provider[0] == []


def test_usage_reduces_remaining_budget():
    budget = deepseek.TokenBudget()
    budget.charge({"total_tokens": 8000, "completion_tokens": 10}, 80)
    assert 16 <= budget.reserve([], 512) < 192
    budget.charge({"total_tokens": 150, "completion_tokens": 2}, 80)
    with pytest.raises(deepseek.ModelFailure, match="budget"):
        budget.reserve([], 512)


def test_missing_evidence_never_calls_provider(client, provider):
    r = client.post("/api/chat", json={"kb_id": "fixture", "question": "年假需要提前几天申请？"})
    assert r.json()["status"] == "refused" and not provider[0]


def test_reference_order_and_deduplication():
    evidence = retrieval.CORPUS[:2]
    claims = [deepseek.Claim(source=i, quote="依据", answer="结论") for i in (2, 1, 2)]
    answer, ordered = generation.render(claims, evidence)
    assert ordered == evidence[::-1]
    assert answer == "结论 [1]\n结论 [2]\n结论 [1]"


def test_audit_outage_hides_draft(client, provider):
    provider[1].extend([GOOD, 503])
    data = stream(client)
    assert data[-1][1]["status"] == "unavailable"
    assert CLAIM["answer"] not in str(data)


@pytest.mark.parametrize("total,completion", [(8192, 20), (700, 513)])
def test_budget_stops_before_audit_and_logs_terminal_status(client, provider, total, completion):
    calls, replies = provider
    replies.append(httpx.Response(200, json={
        "usage": {"total_tokens": total, "completion_tokens": completion},
        "choices": [{"message": {"content": json.dumps(GOOD)}, "finish_reason": "stop"}],
    }))
    events = stream(client)
    result = events[-1][1]
    assert len(calls) == 1
    assert result["status"] == "budget" and result["citations"] == []
    assert not any(kind == "delta" for kind, _ in events)
    trace = client.get("/api/requests/" + result["request_id"]).json()
    assert trace["status"] == "budget"
    assert CLAIM["answer"] not in str(events) + str(trace)

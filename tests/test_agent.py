"""V1.2 entrypoint, authorization boundaries and simulated DeepSeek decisions."""
import json

import httpx
import pytest

from backend.app import config, deepseek, retrieval
from backend.app.schemas import SearchOut


@pytest.fixture(autouse=True)
def mode(monkeypatch):
    monkeypatch.setattr(config, "AGENTIC", True)
    monkeypatch.setattr(config, "RETRIEVAL_ENGINE", "baseline")
    monkeypatch.setattr(config, "GENERATION", "extract")


def ask(client, question, kb="hr", **kwargs):
    r = client.post("/api/chat", json=dict(question=question, kb_id=kb, **kwargs))
    assert r.status_code == 200, r.text
    return r.json()


def provider(monkeypatch, replies):
    monkeypatch.setattr(config, "GENERATION", "deepseek")
    monkeypatch.setattr(config, "API_KEY", "unit-test-only")
    calls = []

    async def post(self, url, **kw):
        assert url == deepseek.ENDPOINT and kw["json"]["model"] == "deepseek-flash"
        payload = kw["json"]["messages"]
        assert "demo-alice" not in str(payload) and "unit-test-only" not in str(payload)
        calls.append(payload)
        reply = replies.pop(0)
        if isinstance(reply, int):
            return httpx.Response(reply)
        return httpx.Response(200, json={"usage":{"total_tokens":80,"completion_tokens":10},
            "choices":[{"finish_reason":"stop","message":{"content":json.dumps(reply)}}]})
    monkeypatch.setattr(httpx.AsyncClient, "post", post)
    return calls


def test_scoped_retry_success(client, monkeypatch):
    original = retrieval.retrieve
    questions = []

    async def delayed(req):
        questions.append(req.query)
        if "病假" in req.query and "附件" not in req.query:
            return SearchOut(request_id=req.request_id, bm25=[], vector=[])
        return await original(req)

    monkeypatch.setattr(retrieval, "retrieve", delayed)
    a = ask(client, "婚假有多少天？病假需要哪些材料？")
    assert a["rounds"] == 2 and a["trace"].count("retrieve")==2
    assert {x["chunk_id"] for x in a["citations"]} == {"hr-12","hr-10"}
    assert len(questions)==len(set(questions))==7
    assert "附件" in questions[-1] and "婚假" not in questions[-1]
    assert a["agent"]["calls"] == a["agent"]["tokens"] == 0


def test_online_all_libraries(client, monkeypatch):
    monkeypatch.setattr(config, "online_for", lambda kb: kb in {"hr", "fixture", "enterprise"})
    plan = {"tasks": ["婚假有多少天？", "ERR-3011 是什么意思？"], "clarify": False}
    claims = [{"source": 1, "quote": "享受婚假 13 天", "answer": "享受婚假 13 天。"},
              {"source": 2, "quote": "RS485 通信超时", "answer": "RS485 通信超时。"}]
    calls = provider(monkeypatch, [plan, {"action": "answer", "missing": [], "query": ""},
                                  {"claims": claims}, {"supported": True}])
    a = ask(client, "".join(plan["tasks"]), "__all__")
    assert a["status"] == "answered" and a["agent"]["mode"] == "deepseek", a
    assert [c["kb_id"] for c in a["citations"]] == ["hr", "enterprise"]
    assert len(calls) == 4


def test_online_plan_and_review(client,monkeypatch):
    plan = {"tasks":["婚假有多少天？","研发岗位试用期工资是多少？"], "clarify":False}
    review = {"action":"answer","missing":[],"query":""}
    claims = [{"source":1,"quote":"享受婚假 13 天","answer":"享受婚假 13 天。"},
              {"source":2,"quote":"研发岗位试用期工资为转正工资的 90%","answer":"研发岗位试用期工资为转正工资的 90%。"}]
    calls = provider(monkeypatch,[plan,review,{"claims":claims},{"supported":True}])
    a = ask(client, "婚假有多少天？研发岗位试用期工资是多少？")
    assert a["status"]=="answered" and len(a["citations"])==2
    assert a["agent"]["calls"]==len(calls)==4 and a["agent"]["tokens"]==320


CLAIM = {"source":1,"quote":"员工提交申请，主管审批。","answer":"员工提交申请，主管审批。"}


@pytest.mark.parametrize("error", ["invalid_quote", "audit"])
def test_self_correction(client,monkeypatch,error):
    bad = {"claims":[dict(CLAIM, answer="员工提交申请，主管审批，奖励 100 元。")]}
    good = {"claims":[CLAIM]}
    replies = [bad] if error=="invalid_quote" else [good,{"supported":False}]
    calls = provider(monkeypatch,replies+[good,{"supported":True}])
    a = ask(client,"年假如何申请？","fixture")
    assert a["status"]=="answered" and a["trace"].count("generate")==2
    assert len(calls)==a["agent"]["calls"] and "100 元" not in str(a)


def test_decision_rewrites_only_gap(client,monkeypatch):
    original = retrieval.retrieve
    queries = []

    async def capture(req):
        queries.append(req.query)
        if req.query != "年假流程 员工提交申请":
            return SearchOut(request_id=req.request_id,bm25=[],vector=[])
        return await original(req)
    monkeypatch.setattr(retrieval,"retrieve",capture)
    calls = provider(monkeypatch,[{"action":"search","missing":[1],"query":"年假流程 员工提交申请"},
                                  {"claims":[CLAIM]},{"supported":True}])
    a = ask(client,"年假如何申请？","fixture")
    assert a["status"]=="answered" and a["rounds"]==2 and len(calls)==3
    assert queries[-1]=="年假流程 员工提交申请"


def test_fail_closed(client,monkeypatch):
    calls = provider(monkeypatch,[{"tasks":["年假"],"clarify":False,"kb_id":"sandbox"}])
    assert client.post("/api/chat",json={"kb_id":"sandbox","question":"年假"}).status_code==403
    assert not calls
    a=ask(client,"婚假有多少天？研发岗位试用期工资是多少？")
    assert a["status"]=="unavailable" and a["citations"]==[] and len(calls)==1


def test_budget_and_usage(client,monkeypatch):
    calls = provider(monkeypatch,[429])
    before = client.get("/api/agent/usage").json()
    other = {"Authorization":"Bearer demo-bob"}
    b = client.get("/api/agent/usage",headers=other).json()
    result=ask(client,"年假如何申请？","fixture")
    assert result["status"]=="unavailable" and len(calls)==1
    monkeypatch.setattr(config,"TOTAL_LIMIT",8)
    assert ask(client,"年假如何申请？","fixture")["status"]=="budget"
    assert len(calls)==1
    after=client.get("/api/agent/usage").json()
    assert after["calls"]==before["calls"]+1 and after["failures"]==before["failures"]+2
    assert client.get("/api/agent/usage",headers=other).json()==b


def test_stream_private_fields_and_followup(client):
    a=ask(client,"婚假有多少天？")
    response=client.post("/api/chat/stream",json={"question":"那多少天？","kb_id":"hr","session_id":a["session_id"]})
    events=[json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]
    steps=[ev for ev in events if "node" in ev]
    assert "上文" in steps[0]["detail"]
    assert all(set(s)=={"node","round","ms","detail","request_id","session_id"} for s in steps)
    assert "13 天" in events[-1]["answer"] and len(events[-1]["agent"]["steps"])==len(steps)
    assert ask(client,"那多少天？")["agent"]["outcome"]=="clarify"
    assert client.post("/api/chat",json={"question":"几天？","kb_id":"fixture","session_id":a["session_id"]}).status_code==409


def test_absolute_call_cap(monkeypatch):
    import asyncio
    async def run():
        calls = provider(monkeypatch,[{"ok": True}]*6)
        budget=deepseek.TokenBudget()
        for _ in range(6):
            await deepseek.complete("test",{},budget,64)
        with pytest.raises(deepseek.ModelFailure,match="budget"):
            await deepseek.complete("test",{},budget,64)
        assert budget.calls==len(calls)==6

    asyncio.run(run())


def test_switch_mode_and_history(client, monkeypatch):
    calls = provider(monkeypatch, [{"claims": [CLAIM]}, {"supported": True}])
    first = ask(client, "年假如何申请？", "fixture", mode="extract")
    assert first["agent"]["mode"] == "extract" and not calls
    sid = first["session_id"]
    from backend.app import storage
    from functools import partial
    assert client.portal.call(partial(storage.recent_context, sid, online=True)) == ""
    second = ask(client, "年假如何申请？", "fixture", session_id=sid, mode="deepseek")
    assert second["status"] == "answered" and len(calls) == 2
    last = ask(client, "年假如何申请？", "fixture", session_id=sid, mode="extract")
    assert last["agent"]["calls"] == 0 and len(calls) == 2
    history = client.get(f"/api/sessions/{sid}/messages").json()
    assert [t["result"]["agent"]["mode"] for t in history] == ["extract","deepseek","extract"]


def test_reject_invalid_or_unauthorized_modes_before_session_creation(client, monkeypatch):
    calls = provider(monkeypatch, [])
    monkeypatch.setattr(config, "BGE_COURSE", True)
    monkeypatch.setattr(config, "DEEPSEEK_KBS", {"207"})
    body = {"question":"年假如何申请？", "kb_id":"fixture"}
    before = client.get("/api/sessions").json()
    for mode, code in [("deepseek",409),("unknown",422)]:
        for url in ("/api/chat","/api/chat/stream"):
            assert client.post(url, json=dict(body, mode=mode)).status_code == code
    assert client.get("/api/sessions").json() == before
    assert not calls


def test_concurrent_modes_are_isolated(client, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    calls = provider(monkeypatch, [{"claims": [CLAIM]}, {"supported": True}])
    started, release = Event(), Event()
    draft = deepseek.draft

    async def pending(*args):
        import asyncio
        started.set()
        assert await asyncio.to_thread(release.wait, 8)
        return await draft(*args)

    monkeypatch.setattr(deepseek, "draft", pending)
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(ask, client, "年假如何申请？", "fixture", mode="deepseek")
        try:
            assert started.wait(8)
            r = client.post("/api/chat/stream", headers={"Authorization":"Bearer demo-bob"},
                            json={"question":"婚假有多少天？","kb_id":"hr","mode":"extract"})
            assert "event: done" in r.text and '"mode": "extract"' in r.text
            assert not calls
        finally:
            release.set()
        assert future.result()["agent"]["mode"] == "deepseek"
    assert len(calls) == 2

"""Interactive DeepSeek must retain verified answers when a rewrite fails."""
import pytest
from test_agent import ask, mode, provider, CLAIM
from backend.app import deepseek


@pytest.mark.parametrize("replies", [
    [429], [402], [{"claims":[]}], [{"claims":[dict(CLAIM,answer="需要等 99 天。")]}],
    [{"claims":[CLAIM]}, {"supported":False}],
])
def test_keep_verified_answer(client, monkeypatch, replies):
    provider(monkeypatch, replies)
    q = "年假如何申请？"
    base = ask(client,q,"fixture",mode="extract")
    online = ask(client,q,"fixture",mode="deepseek")
    assert online["status"] == "answered"
    assert online["answer"] == base["answer"]
    assert online["citations"] == base["citations"]
    assert online["agent"]["steps"][-1]["detail"].startswith("已采用本地")


def test_timeout_approval_and_repeat(client, monkeypatch):
    provider(monkeypatch, [])
    async def timeout(*args):
        raise TimeoutError()
    monkeypatch.setattr(deepseek,"polish",timeout)
    q = "请两天假需要谁审批？"
    first = ask(client,q,"__all__",mode="deepseek")
    second = ask(client,q,"__all__",mode="deepseek",session_id=first["session_id"])
    assert "由部门负责人审批" in first["answer"]
    assert "部门负责人" in second["answer"] and second["answer"] != first["answer"]
    assert second["citations"] == first["citations"]


def test_no_dropped_task(client, monkeypatch):
    calls = provider(monkeypatch,[{"claims":[dict(source=1,quote="享受婚假 13 天",answer="享受婚假 13 天。")]}])
    a = ask(client,"婚假有多少天？ERR-3011 是什么意思？","__all__",mode="deepseek")
    assert len(calls)==1 and a["status"]=="answered"
    assert {c["kb_id"] for c in a["citations"]} == {"hr","enterprise"}
    assert "13 天" in a["answer"] and "RS485" in a["answer"]


def test_use_verified_rewrite(client, monkeypatch):
    reply = "先由员工提交申请，再由主管审批。"
    calls = provider(monkeypatch,[{"claims":[dict(CLAIM,answer=reply)]},{"supported":True}])
    a = ask(client,"年假如何申请？","fixture",mode="deepseek")
    assert len(calls)==2 and a["answer"] == reply+" [1]"


@pytest.mark.parametrize("role", ["部门负责人","总经理"])
def test_verified_band(client, monkeypatch, role):
    answer = f"这次请假请找{role}审批。"
    calls = provider(monkeypatch,[{"claims":[{"source":1,"answer":answer}]},{"supported":True}])
    a = ask(client,"请两天假需要谁审批？","__all__",mode="deepseek")
    assert "部门负责人" in a["answer"]
    assert len(calls) == (2 if role=="部门负责人" else 1)
    assert (a["answer"] == answer+" [1]") == (role=="部门负责人")

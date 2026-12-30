import json
from test_agent import ask, mode, provider
from backend.app.ai import dialogue
from backend.app import generation, deepseek


def test_contextual_chat(client,monkeypatch):
    replies = [{"reply":"你好，今天想了解什么？"}, {"reply":"我在，你想从哪里开始？"},
               {"reply":"你好，想继续聊年假吗？"}]
    calls = provider(monkeypatch,replies)
    a = ask(client,"你好！")
    b = ask(client,"你好",session_id=a["session_id"])
    assert a["answer"] != b["answer"] and b["rounds"] == 0 and not b["citations"]
    assert json.loads(calls[1][1]["content"])["repeat"] is True
    c = ask(client,"你好，我工龄12年司龄3年年假多少天？")
    assert "14 天" in c["answer"] and c["agent"]["calls"] == 0
    d = ask(client,"哈喽",session_id=c["session_id"])
    assert "年假" in d["answer"] and "12年" not in str(calls[-1])
    assert "超过" in ask(client,"那15天呢？",session_id=c["session_id"])["answer"]


def test_guide_boundaries(client,monkeypatch):
    calls = provider(monkeypatch,[{"reply":"你有三十天年假。"},429,{"reply":"你好，想查什么？"}])
    for _ in range(2):
        a = ask(client,"你好")
        assert "三十天" not in a["answer"] and a["citations"]==[]
        assert "本地引导" in a["agent"]["steps"][0]["detail"]
    b = ask(client,"婚假有几天？",mode="extract")
    ask(client,"你好",session_id=b["session_id"])
    assert not json.loads(calls[-1][1]["content"])["topic"]
    assert dialogue.route("你好，请问公司有几天婚假？")[0]=="question"
    assert dialogue.route("谢谢，工资怎么算？")[1]=="工资怎么算？"


def test_followup_and_approval(client):
    a = ask(client,"你好，请两天假需要谁审批？", "__all__")
    sid = a["session_id"]
    b = ask(client,"请两天假需要谁审批？","__all__",session_id=sid)
    c = ask(client,"那5天呢？","__all__",session_id=sid)
    assert a["citations"] == b["citations"] and a["answer"]!=b["answer"]
    assert "部门负责人" in a["answer"].splitlines()[0]
    assert "3 天" in b["answer"].splitlines()[0]
    assert "分管副总" in c["answer"].splitlines()[0]
    assert "分管副总" in ask(client,"为什么？","__all__",session_id=sid)["answer"].splitlines()[0]
    assert ask(client,"为什么？")["agent"]["outcome"]=="clarify"


def test_fact_followup(client):
    a = ask(client,"病假需要哪些材料？")
    b = ask(client,"那工资怎么算？",session_id=a["session_id"])
    assert a["citations"]==b["citations"] and "基本工资" in b["answer"].splitlines()[0]
    assert not generation.consistent("分管副总审批","部门负责人审批")
    assert not generation.consistent("可报销五百元","可报销三百元")


def test_repeat_style(client,monkeypatch):
    claim={"source":1,"quote":"员工提交申请，主管审批。","answer":"员工提交申请，主管审批。"}
    calls=provider(monkeypatch,[{"claims":[claim]},{"supported":True}]*3)
    a=ask(client,"年假如何申请？","fixture")
    for q in ("为什么？","简短点"):
        assert ask(client,q,"fixture",session_id=a["session_id"])["status"]=="answered"
    assert [json.loads(c[1]["content"])["style"] for c in calls[::2]]==["direct","explain","brief"]


def test_unresolved_reference(client,monkeypatch):
    calls=provider(monkeypatch,[{"relation":"unclear"}])
    a=ask(client,"我们年假多少天")
    b=ask(client,"这种情况该联系谁？",session_id=a["session_id"])
    assert len(calls)==1 and b["agent"]["outcome"]=="clarify" and not b["citations"]

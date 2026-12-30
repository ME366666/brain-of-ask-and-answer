import pytest
from test_agent import ask, mode, provider
from backend.app.ai import dialogue


@pytest.mark.parametrize("online", [False, True])
def test_identity_policy_why_brief(client, monkeypatch, online):
    calls = provider(monkeypatch, [{"claims":[{"source":1,"answer":"这次找部门负责人审批。"}]},
                                  {"supported":True}]) if online else []
    sid = None
    def send(q):
        nonlocal sid
        a = ask(client, q, "__all__", session_id=sid, mode="deepseek" if online else "extract")
        sid = a["session_id"]
        print(q, a["agent"]["outcome"], a["answer"].split("\n\n")[0][:120])
        return a
    first = send("你是谁呀？请两天假需要谁审批？")
    why = send("为什么？")
    brief = send("能说得简单点吗？")
    assert "知澜" in first["answer"] and "知澜" not in why["answer"]
    assert all(a["agent"]["outcome"] == "answered" and len(a["citations"]) == 1
               and "部门负责人" in a["answer"].splitlines()[0] for a in [first,why,brief])
    assert "超过 1 天" in why["answer"] and "不超过 3 天" in why["answer"]
    assert len(brief["answer"].splitlines()[0]) < 24
    assert first["citations"] == why["citations"] == brief["citations"]
    if online:
        assert len(calls)==2 and "你是谁" not in str(calls)


def test_smalltalk_after_business(client):
    a = ask(client, "请两天假谁审批？")
    for q in ("你是谁呀？", "为什么？", "可以简单一点吗？"):
        b = ask(client, q, session_id=a["session_id"])
        assert not b["citations"] and b["rounds"] == 0 and "审批" not in b["answer"]


def test_real_missing_and_greeting(client):
    a = ask(client, "你好！请两天假需要谁审批？公司食堂的午餐补贴标准是多少？谢谢！", "__all__")
    assert a["agent"]["outcome"] == "partial"
    visible = a["answer"].split("\n\n")[0]
    assert "部门负责人" in visible and "午餐补贴" in visible and "谢谢" not in visible
    assert "总经理" not in visible


def test_duration_after_mixed(client):
    a = ask(client, "请两天假需要谁审批？你叫什么名字？", "__all__")
    assert "知澜" in a["answer"] and "部门负责人" in a["answer"].splitlines()[0]
    b = ask(client, "那五天呢？", "__all__", session_id=a["session_id"])
    assert "分管副总" in b["answer"].splitlines()[0] and "知澜" not in b["answer"]
    c = ask(client, "ERR-3011 如何处理？", "__all__", session_id=a["session_id"])
    assert "审批" not in c["answer"] and "RS485" in c["answer"]


@pytest.mark.parametrize("text", ["你好，你是谁啊？请两天假谁审批？", "你是谁呀,请两天假谁审批？",
                                  "你会什么？请两天假谁审批？谢谢。"])
def test_split(text):
    assert dialogue.route(text) == ("question", "请两天假谁审批？")

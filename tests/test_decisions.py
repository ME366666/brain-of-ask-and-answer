import json
import pytest
from backend.app import planning
from test_agent import ask, mode, provider


def proposal(*tasks, intent="lookup"):
    return {"intent":intent,"needs":"none","style":"direct",
            "tasks":[{"question":q,"keywords":kw} for q,kw in tasks]}


@pytest.mark.parametrize("q",["请5天假谁审批","请2天假总经理审批吗","年假怎么申请","请假谁审批"])
def test_plan_cannot_invent_or_drop_conditions(q):
    plan=planning.Decision(**proposal((q,"审批权限")))
    assert not planning.valid_plan(plan,"请两天假找谁签字","")


def test_context_and_numbers():
    plan=planning.Decision(**proposal(("请2天假谁审批","请假审批权限"),intent="followup"))
    assert planning.valid_plan(plan,"那找谁签字","请两天假")
    assert not planning.valid_plan(plan,"那找谁签字","")


def test_real_intent(client,monkeypatch):
    q="我想休两天假，应该把申请送交哪位领导签字？"
    plan=proposal(("请两天假谁审批？","请假审批权限"))
    calls=provider(monkeypatch,[plan,{"claims":[{"source":1,"answer":"找部门负责人审批。"}]},{"supported":True}])
    a=ask(client,q,"__all__",mode="deepseek")
    assert a["answer"]=="找部门负责人审批。 [1]" and len(a["citations"])==1
    assert json.loads(calls[-1][1]["content"])["question"]==q
    assert a["rounds"]==2


def test_multiple_implicit_goals(client,monkeypatch):
    q="我想知道年假该什么时候提，还想弄明白 ERR-3011 怎么排查"
    plan=proposal(("年假应该在什么时候提出申请？","年假提前申请"),("ERR-3011 如何处理？","ERR-3011 现场处理步骤"))
    calls=provider(monkeypatch,[plan,{"claims":[{"source":1,"answer":"原则上须提前 5 个工作日申请，避开生产高峰期与项目关键节点。"},
            {"source":2,"answer":"按 A/B 接反、串口参数不一致、从站地址错误、终端电阻缺失的顺序排查。"}]},{"supported":True}])
    a=ask(client,q,"__all__",mode="deepseek")
    assert len(calls)==3 and len(a["citations"])==2 and "[2]" in a["answer"], a["trace"]


def test_ask_for_detail(client,monkeypatch):
    calls=provider(monkeypatch,[dict(intent="clarify",needs="subject",tasks=[],style="direct")])
    a=ask(client,"这个事情接下来我怎么办？","__all__",mode="deepseek")
    assert a["agent"]["outcome"]=="clarify" and not a["citations"] and len(calls)==1


def test_never_use_unaudited_rewrite(client,monkeypatch):
    plan=proposal(("请两天假谁审批？","请假审批权限"))
    provider(monkeypatch,[plan,{"claims":[{"source":1,"answer":"找部门负责人审批。"}]},{"supported":False}])
    a=ask(client,"离开两天，交谁签字","__all__",mode="deepseek")
    assert a["status"]=="refused" and not a["citations"]


def test_search_decision(client,monkeypatch):
    calls=provider(monkeypatch,[{"action":"search","missing":[2],"query":"食堂餐补 每餐补助标准"}])
    a=ask(client,"婚假有多少天？公司食堂的午餐补贴标准是多少？","hr",mode="deepseek")
    assert len(calls)==1 and a["agent"]["outcome"]=="partial"
    assert any("按证据缺口" in step["detail"] for step in a["agent"]["steps"])
    assert len(a["citations"])==1


def test_signature_follow_up(client,monkeypatch):
    replies=[]
    for role in ["部门负责人","分管副总"]:
        replies.extend([{"claims":[{"source":1,"answer":f"找{role}审批。"}]},{"supported":True}])
    provider(monkeypatch,replies)
    first=ask(client,"我有私事得离开公司两天，假条交给谁签字？","__all__",mode="deepseek")
    assert "部门负责人" in first["answer"]
    for q,expected in [("那改成五天呢？","分管副总"),("为什么？","超过 3 天"),("简单点","分管副总")]:
        a=ask(client,q,"__all__",mode="deepseek",session_id=first["session_id"])
        assert expected in a["answer"].splitlines()[0]
        assert len(a["citations"])==1


@pytest.mark.parametrize("text", ["部门负责人已经批准。","部门负责人审批，一定通过。","部门负责人同意，不用审批。"])
def test_approval_is_not_granted(client,monkeypatch,text):
    calls=provider(monkeypatch,[{"claims":[{"source":1,"answer":text}]}])
    a=ask(client,"请两天假需要谁审批？","__all__",mode="deepseek")
    assert len(calls)==1 and text not in a["answer"]
    assert "由部门负责人审批" in a["answer"]


def test_unclear_absence_is_not_a_leave_approval(client,monkeypatch):
    calls=provider(monkeypatch,[])
    a=ask(client,"我需要离岗两天，这事该交给谁签字？","__all__",mode="deepseek")
    assert not calls and not a["citations"] and a["agent"]["outcome"]=="clarify"
    assert "因公外出" in a["answer"]


def test_wrong_leave_policy_is_not_a_fallback():
    from backend.app.decisions import wrong_policy
    assert wrong_policy({"事假"}, "年假申请分两步。员工提交申请，主管审批。")
    assert not wrong_policy({"事假"}, "所有假期先提交申请。年假另附证明。")

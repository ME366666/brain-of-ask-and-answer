"""V1.2 对话回归，调用真实聊天入口和已授权样本，不访问外部服务。"""
import json

import pytest

from backend.app import config


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setattr(config, "AGENTIC", True)
    monkeypatch.setattr(config, "RETRIEVAL_ENGINE", "baseline")
    monkeypatch.setattr(config, "GENERATION", "extract")


def ask(client, text, prev=None, kb="hr", **extra):
    body = dict(kb_id=kb, question=text, session_id=prev and prev["session_id"], **extra)
    response = client.post("/api/chat", json=body)
    assert response.status_code == 200, response.text
    return response.json()


def test_annual_conversation(client):
    first = ask(client, "我们年假多少天")
    assert [c["chunk_id"] for c in first["citations"]] == ["hr-8", "hr-9"]
    assert "21 天" in first["answer"] and "工龄" in first["answer"]
    second = ask(client, "我一年请假100天可以吗", first)
    assert "100 天" in second["answer"] and "超过" in second["answer"]
    assert "如果" in second["answer"] and "病假" in second["answer"]
    assert second["citations"] == first["citations"]
    assert "上文" in second["agent"]["steps"][0]["detail"]
    for i, ref in enumerate(second["citations"], 1):
        assert client.get(f"/api/citations/{second['request_id']}/{i}").json() == ref
    third = ask(client, "那十天呢？", second)
    assert "10 天" in third["answer"] and "司龄" in third["answer"]
    assert "病假条" in ask(client, "病假需要哪些材料？", third)["answer"]


def test_clarify_leave_type(client):
    q = ask(client, "我一年请假100天可以吗？")
    assert q["agent"]["outcome"] == "clarify" and "年假" in q["answer"] and not q["citations"]
    assert "100 天" in ask(client, "我说的是年假", q)["answer"]
    assert "100 天" not in ask(client, "年假有几天？")["answer"]


@pytest.mark.parametrize("q", ["一年能休几天年假？", "咱们的带薪年休假一共多少天", "年假最多能休多久？"])
def test_paraphrases(client, q):
    assert "21 天" in ask(client, q)["answer"]


def test_personal_days(client):
    a = ask(client, "年假能休一百天吗？")
    assert "100 天" in a["answer"] and "超过" in a["answer"]
    b = ask(client, "我累计工龄12年，在公司工作3年", a)
    assert "14 天" in b["answer"]
    c = ask(client, "那15天可以吗？", b)
    assert "超过" in c["answer"] and "14 天" in c["answer"]
    invalid = ask(client, "工龄3年，司龄5年，年假有几天？")
    assert invalid["agent"]["outcome"] == "clarify"


def test_no_inference_from_another_library(client):
    assert not ask(client, "年假能休100天吗？", kb="fixture")["citations"]


def test_rules_from_evidence_only(client):
    rows = json.loads((config.ROOT/"mock/chunks.json").read_text(encoding="utf8"))[1:3]
    rows[1]["text"] = rows[1]["text"].replace("6 天", "7 天")
    config.LOCAL_CORPUS.write_text(json.dumps(rows), encoding="utf8")
    a = ask(client, "我们年假多少天？")
    assert "22 天" in a["answer"] and "21 天" not in a["answer"]
    config.LOCAL_CORPUS.write_text(json.dumps(rows[:1]), encoding="utf8")
    b = ask(client, "我们年假多少天？")
    assert b["agent"]["outcome"] == "partial" and "22 天" not in b["answer"]


def test_online_arithmetic_stays_local(client, monkeypatch):
    monkeypatch.setattr(config, "GENERATION", "deepseek")
    monkeypatch.setattr(config, "API_KEY", "test-only")
    a = ask(client, "我们年假多少天", mode="deepseek")
    b = ask(client, "我一年请假100天可以吗", a, mode="deepseek")
    assert "超过" in b["answer"] and b["agent"]["calls"] == 0


def test_followup_code(client):
    a = ask(client, "ERR-3011 如何处理？", kb="enterprise")
    b = ask(client, "那它会对数据采集造成影响吗？", a, "enterprise")
    assert "影响采集：部分" in b["answer"] and b["citations"] == a["citations"]
    assert "ERR-3011" in ask(client, "那它严重吗？", b, "enterprise")["answer"]


@pytest.mark.parametrize("amount", ["两千六百元", "2600块", "2600", "2,600元"])
def test_approval(client, amount):
    a = ask(client, f"报销{amount}谁审批？", kb="enterprise")
    assert "审批人：分管副总" in a["answer"]
    b = ask(client, "那6000元呢？", a, "enterprise")
    assert "审批人：总经理" in b["answer"] and "办公会" not in b["answer"]
    assert ask(client, "报销五千元谁审批？", kb="enterprise")["agent"]["outcome"] == "clarify"


def test_switch_role(client):
    a = ask(client, "普通员工去北京出差住宿上限是多少？", kb="enterprise")
    assert "700 元" in ask(client, "那经理呢？", a, "enterprise")["answer"]


def test_joint_request(client):
    a = ask(client, "ERR-3011的处理步骤和整机质保期限分别是什么？", kb="enterprise")
    assert "ERR-3011" in a["answer"] and "24 个月" in a["answer"]
    assert len(a["citations"]) == 2


def test_stream_and_user_boundaries(client):
    first = ask(client, "我们年假多少天")
    body = dict(kb_id="hr", question="那我能休一百天吗？", session_id=first["session_id"])
    other = {"Authorization": "Bearer demo-bob"}
    assert client.post("/api/chat/stream", json=body, headers=other).status_code == 404
    result = client.post("/api/chat/stream", json=body)
    events = [json.loads(line[6:]) for line in result.text.splitlines() if line.startswith("data: ")]
    final = events[-1]
    assert "100 天超过" in final["answer"] and final["citations"] == first["citations"]
    history = client.get(f"/api/sessions/{body['session_id']}/messages").json()
    assert history[-1]["result"]["answer"] == final["answer"]


def test_years_complete_pending_request(client):
    a = ask(client, "我能休15天年假吗？")
    b = ask(client, "我工龄十二年", a)
    c = ask(client, "司龄三年", b)
    assert "15 天超过" in c["answer"] and "14 天" in c["answer"]


def test_conflict_and_incomplete_policy(client):
    rows = json.loads((config.ROOT/"mock/chunks.json").read_text(encoding="utf8"))[1:3]
    other = dict(rows[0], doc_id="new", chunk_id="new", text=rows[0]["text"].replace("15 天", "16 天"))
    config.LOCAL_CORPUS.write_text(json.dumps(rows+[other]), encoding="utf8")
    a = ask(client, "年假有几天？")
    assert a["agent"]["outcome"] == "clarify" and not a["citations"]
    rows[1]["text"] = rows[1]["text"].replace("合并使用", "不可合并使用")
    config.LOCAL_CORPUS.write_text(json.dumps(rows), encoding="utf8")
    b = ask(client, "我们年假多少天？")
    assert "暂不合计" in b["answer"] and "21 天" not in b["answer"]


@pytest.mark.parametrize("question", ["报销两千六谁批？", "报销100美元谁批？", "报销5000块谁审批？", "报销0元谁审批？"])
def test_money_ambiguity(client, question):
    reply = ask(client, question, kb="enterprise")
    assert not reply["citations"] and reply["agent"]["outcome"] == "clarify"


@pytest.mark.parametrize("question", ["ERR-3011的负责人是谁？", "ERR-3011维修需要几天？", "备机颜色是什么？"])
def test_no_missing_fields(client, question):
    reply = ask(client, question, kb="enterprise")
    assert not reply["citations"] and reply["status"] == "refused"


def test_course_rows_with_different_ids(client, monkeypatch):
    from backend.app.services import library
    from backend.app.ai.local import corpus
    rows = [row.model_copy(update={"doc_id":"52", "chunk_id":str(i), "location":f"片段 {i}"})
            for i, row in enumerate(corpus()[1:3], 2)]
    async def current_rows(tenant, kb):
        assert (tenant, kb) == ("demo", "hr")
        return rows
    monkeypatch.setattr(library, "rows", current_rows)
    monkeypatch.setattr(config, "MODE", "course")
    a = ask(client, "我们年假多少天")
    assert "21 天" in a["answer"]
    assert [c["location"] for c in a["citations"]] == ["片段 2", "片段 3"]

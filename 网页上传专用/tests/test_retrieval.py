import pytest

from backend.app import config, retrieval
from backend.app.ai import local
from backend.app.ai.queries import scenario, variants
from backend.app.graph import rewrite
from backend.app.schemas import Chunk, SearchIn
from scripts.evaluate_retrieval import benchmark


def chunk(doc, text, **scope):
    return Chunk(tenant_id=scope.get("tenant", "demo"), kb_id=scope.get("kb", "hr"),
                 doc_id=doc, chunk_id="section-7", title="操作手册", location="第七节", text=text)


def request(query):
    return SearchIn(request_id="trial", tenant_id="demo", user_id="alice", kb_id="hr", query=query)


def test_follow_up_and_variants():
    original, brief, expanded = variants("年假怎么请")
    assert (original, brief) == ("年假怎么请", "年假申请")
    assert "年休假办理流程" in expanded and len({original, brief, expanded}) == 3
    state = dict(previous="试用期员工如何申请年假？", question="他们要提前几天申请？")
    queries = [rewrite(dict(state, rounds=n))["query"] for n in range(3)]
    assert len(set(queries)) == 3
    assert all("试用期员工" in q and "年假" in local.normalize(q) and "提前" in q for q in queries)
    assert rewrite(dict(state, rounds=0, previous=""))["query"] == state["question"]


def test_scope_reuse_and_refresh():
    req = request("设备借用")
    doc = chunk("new", "设备借用须登记。")
    rows = [doc, chunk("new", "设备借用其他租户", tenant="other"),
            chunk("new", "设备借用其他库", kb="fixture")]
    local.build_index.cache_clear()
    hits = local.search(req, rows)
    assert retrieval.rrf(hits) == [doc]
    assert hits.bm25[0].rank == hits.vector[0].rank == 1
    renamed = doc.model_copy(update={"doc_id": "renamed"})
    assert retrieval.rrf(local.search(req, [renamed])) == [renamed]
    assert local.build_index.cache_info().hits == 1
    assert not retrieval.rrf(local.search(req, [chunk("new", "交通补贴按月发放。")]))


def test_specific_policy_beats_generic_and_rrf_preserves_doc_ids():
    req = request("试用期员工如何申请年假？")
    general = chunk("general", "员工年假申请须提交申请，员工如何申请年假参见附件。")
    special = chunk("special", "试用期年假申请由导师复核。")
    hits = local.search(req, [general, special])
    for channel in (hits.bm25, hits.vector):
        for h in channel:
            h.rank = 1 if h.doc_id == "general" else 2
    assert retrieval.rrf(hits) == [general, special]
    assert retrieval.rerank(req.query, hits) == [special]
    hits.vector[0].rank = 3
    with pytest.raises(ValueError, match="ranking"):
        retrieval.validate_hits(req, hits)


def test_scenario_is_never_evidence(client):
    question = "刚入职想休年假，怎么办？"
    result = client.post("/api/chat", json=dict(kb_id="hr", question=question)).json()
    assert result["status"] == "answered"
    assert scenario(question) not in result["answer"]
    assert result["citations"] == [next(c.model_dump() for c in local.CORPUS if c.chunk_id == "hr-17")]


def test_benchmark_new_ids():
    report = benchmark()
    assert report["metrics"]["cases"] >= 15
    for row in report["records"]:
        assert row["target"].startswith("part-")
        assert row["ranks"]["rrf"] <= 5
        assert row["ranks"]["rerank"] == 1

def test_context_chain_and_topic_change():
    from backend.app.ai.queries import history_context, resolve
    from types import SimpleNamespace
    def turn(q, status="answered"):
        return SimpleNamespace(question=q, result={"status": status})
    history = [turn("他们要提前几天申请？"), turn("试用期员工怎么请年假？")]
    previous = history_context(history)
    query = resolve("那要怎么申请？", previous)
    assert "试用期员工年假" in query and "提前" not in query
    assert resolve("那婚假有几天？", previous) == "那婚假有几天？"
    assert not history_context([turn("未知", "refused"), *history])


def test_model_faults(client, monkeypatch):
    from backend.app.ai import neural
    monkeypatch.setattr(config, "RETRIEVAL_ENGINE", "bge")
    monkeypatch.setattr(local, "lexical", local.terms)
    local.build_index.cache_clear()
    def fail(*args):
        raise RuntimeError("private model path")
    monkeypatch.setattr(neural, "encode", fail)
    body = {"question": "年假申请", "kb_id": "hr"}
    result = client.post("/api/chat", json=body).json()
    assert result["status"] == "unavailable" and not result["citations"]
    monkeypatch.setattr(retrieval, "local_search", lambda req: retrieval.mock_search.local_search(req))
    monkeypatch.setattr(neural, "rerank", fail)
    result = client.post("/api/chat", json=body).json()
    assert result["status"] == "unavailable" and not result["citations"]
    assert result["trace"][-2:] == ["rerank", "fallback"]
    assert "private" not in str(result)
    local.build_index.cache_clear()

def test_time_question_needs_time_evidence():
    question = "实验室周日几点开门？"
    unrelated = chunk("training", "实验室使用前须完成培训。")
    schedule = chunk("hours", "实验室周日开放时间为 09:00 至 17:00。")
    assert not local.rerank(question, [unrelated])
    assert local.rerank(question, [unrelated, schedule]) == [schedule]


def test_followup_reuses_only_relevant_travel_details():
    from backend.app.ai.queries import resolve
    first = "普通员工到杭州，酒店每晚的含税上限是多少？"
    next_q = resolve("换成总监呢？", first)
    assert "杭州" in next_q and "总监" in next_q and "普通员工" not in next_q
    assert "杭州" in resolve("那我住两晚呢？", next_q)
    assert "杭州" not in resolve("如果去南京住两晚呢？", next_q)
    assert resolve("换成总监呢？", "谁批年假？") == "换成总监呢？"
    assert resolve("这笔能留多久？", "加班能调休吗？") == "调休，这笔能留多久？"


@pytest.mark.parametrize("previous,question,expected", [
    ("实习生能申请培训吗？", "换成正式员工呢？", "正式员工能申请培训吗？"),
    ("普通员工去成都，酒店含税标准是什么？", "改成项目经理呢？", "项目经理去成都，酒店含税标准是什么？"),
    ("年假要主管审批吗？", "换成总监呢？", "换成总监呢？"),
    ("主管和实习生的培训流程一样吗？", "换成总监呢？", "换成总监呢？"),
    ("病假和年假如何申请？", "要提前几天？", "要提前几天？"),
    ("试用期员工如何申请年假？", "那培训怎么申请？", "那培训怎么申请？"),
])
def test_context_resolution(previous, question, expected):
    from backend.app.ai.queries import resolve
    assert resolve(question, previous) == expected


@pytest.mark.parametrize("previous", [
    "请问试用期员工如何申请年假？",
    "我是试用期员工，如何申请年假？",
    "请问一下，我是试用期员工，如何申请年假？",
    "试用期员工请年假要主管审批吗？",
    "试用期员工申请年假需要部门经理批准吗？",
])
def test_followup_identifies_applicant(previous):
    from backend.app.ai.queries import resolve
    assert resolve("他们要提前几天申请？", previous) == "试用期员工年假，他们要提前几天申请？"


def test_applicant_is_not_approver_or_comparison():
    from backend.app.ai.queries import resolve
    follow = "他们要提前几天申请？"
    for prev in ("请问年假由主管审批吗？", "正式员工和试用期员工年假一样吗？", "主管审批年假需要几天？"):
        assert resolve(follow, prev) == "年假，" + follow
    assert resolve("换成正式员工呢？", "我是试用期员工，年假由主管审批吗？") == "我是正式员工，年假由主管审批吗？"

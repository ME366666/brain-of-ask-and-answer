"""只用开发样本覆盖误过滤、错误放行、生成故障和证据隔离。"""
import numpy as np
import pytest

from backend.app import config, retrieval
from backend.app.ai import hyde, local, neural, vector_store
from backend.app.schemas import Chunk, Hit, SearchIn, SearchOut


def hit(doc, score, rank=1):
    return Hit(tenant_id="demo", kb_id="hr", doc_id=doc, chunk_id="1", title="指南",
               text="仪器启用前，应接受培训。", location="第一节", score=score, rank=rank)


@pytest.mark.parametrize("score,second,agree,logit,expected", [
    (.68, .49, False, .6, True),
    (.68, .65, False, .6, False),
    (.58, .36, True, -1.05, True),
    (.58, .36, False, -1.05, False),
    (.58, .36, True, -4, False),
])
def test_weak_overlap(monkeypatch, score, second, agree, logit, expected):
    monkeypatch.setattr(config, "RETRIEVAL_ENGINE", "bge")
    monkeypatch.setattr(neural, "rerank", lambda q, docs: [logit] * len(docs))
    first = hit("a", score)
    hits = SearchOut(request_id="t", bm25=[first] if agree else [],
                     vector=[first, hit("b", second, 2)])
    question = "打算操作设备要学些什么"
    picks = retrieval.rerank(question, hits)
    assert [c.doc_id for c in picks] == (["a"] if expected else [])
    assert not retrieval.rerank("这个设备几点开放？", hits)
    monkeypatch.setattr(config, "MODE", "http")
    assert not retrieval.rerank(question, hits)


def test_hypothesis_is_vector_only(monkeypatch):
    monkeypatch.setattr(config, "HYDE_MODE", "qwen")
    monkeypatch.setattr(config, "RETRIEVAL_ENGINE", "bge")
    monkeypatch.setattr(local, "lexical", local.terms)
    fake = "假设中的虚构条款及编号九十九。"
    monkeypatch.setattr(hyde, "generate", lambda _: fake)
    calls = []
    def encode(batch):
        calls.append(batch)
        return np.array([[0., 1.] if batch == [fake] else [1., 0.]])
    monkeypatch.setattr(neural, "encode", encode)
    monkeypatch.setattr(vector_store, "sqlite_matrix", lambda *args: np.eye(2))
    req = SearchIn(request_id="t", tenant_id="demo", kb_id="hr", user_id="alice", query="仪器启用")
    docs = [Chunk.model_validate(h.model_dump(exclude={"score", "rank"}))
            for h in (hit("a", .6), hit("b", .5))]
    hits = local.search(req, docs)
    assert calls[1] == [fake] and fake not in hits.model_dump_json()
    assert hits.vector[0].score == pytest.approx(.7 / np.hypot(.7, .3))
    assert hits.bm25 == local.search(req, docs, hypothesis="").bm25
    local.build_index.cache_clear()


def test_failure_does_not_log_query(monkeypatch, caplog):
    def broken(q):
        raise TimeoutError(q)
    monkeypatch.setattr(hyde, "generate", broken)
    assert hyde.hypothesis("保密问题") == ""
    assert "保密问题" not in caplog.text
    monkeypatch.setattr(hyde, "generate", lambda q: q)
    assert hyde.hypothesis("这个问题不应该被原样返回") == ""


@pytest.mark.skipif(config.RETRIEVAL_ENGINE != "bge", reason="needs BGE")
def test_campus_regression():
    from scripts.evaluate_campus import evaluate
    rows = evaluate()
    assert rows[1]["predicted"] == 1 and rows[6]["predicted"] == 6
    assert all(r["correct"] for r in rows if r["expected"] is None)

@pytest.mark.skipif(config.RETRIEVAL_ENGINE != "bge" or not (hyde.MODEL / "model_q4.onnx").exists(),
                    reason="optional local Qwen weights")
def test_real_hyde_api(client, monkeypatch):
    monkeypatch.setattr(config, "HYDE_MODE", "qwen")
    seen = []
    original = hyde.hypothesis

    def capture(question):
        value = original(question)
        seen.append(value)
        return value

    monkeypatch.setattr(hyde, "hypothesis", capture)
    body = {"kb_id": "hr", "question": "刚入职想休年假，怎么办？"}
    result = client.post("/api/chat", json=body).json()
    assert seen and seen[0] and seen[0] != body["question"]
    assert result["status"] == "answered"
    assert [c["chunk_id"] for c in result["citations"]] == ["hr-17"]
    assert seen[0] not in result["answer"]
    count = len(seen)
    assert client.post("/api/chat", json=dict(body, kb_id="sandbox")).status_code == 403
    assert len(seen) == count


def test_frozen_metric_definitions():
    pytest.importorskip("duckdb")
    from scripts.evaluate_heldout import metrics
    rows = [
        {"gold": "a", "arm": {"rrf": ["a"], "selected": None}},
        {"gold": "b", "arm": {"rrf": [], "selected": None}},
        {"gold": "c", "arm": {"rrf": ["d", "c"], "selected": "d"}},
        {"gold": None, "arm": {"rrf": ["a"], "selected": None}},
    ]
    assert metrics(rows, "arm") == dict(hit_at_5=2, top1=0, correct_rejections=1,
                                      total_correct=1, false_filter=1, wrong_source=1)

from dataclasses import replace

import numpy as np
import pytest

from backend.app import config
from backend.app.ai import answerability as aa, local, reader, sufficiency
from backend.app.schemas import Chunk, Hit, SearchOut

DOC = Chunk(tenant_id="demo", kb_id="hr", doc_id="d", chunk_id="p",
            title="资料", text="年假提前五天申请。", location="正文")
KEYS = [("d", "p")]
Q = "年假提前几天申请？"
SPAN = reader.Reading(4, 6, 4., .85, 2., 2, 0.)


def test_span_limits_and_original_indices():
    a = np.array([0., 100., 1., 7., 2.])
    b = np.array([0., 100., 3., 1., 8.])
    assert reader.best_span(a, b, 2, 3)[:3] == (1, 2, 15.)
    assert reader.normalize("Ａ ２天") == ("A2天", [0, 2, 3])


@pytest.mark.parametrize("p,margin,overlap,rejected", [
    (.01, -1, .3, True), (.01, 0, .3, False), (.01, -1, .29, False), (.075, -1, .3, False)
])
def test_rejection_requires_all_signals(p, margin, overlap, rejected):
    assert aa.reject(p, replace(SPAN, margin=margin), overlap, .075) == rejected


def test_fallback_and_multiple_passages():
    other = DOC.model_copy(update={"chunk_id": "second"})
    prior = [DOC, other]
    def score(q, doc, *args):
        return (.01 if doc is DOC else .9), replace(SPAN, margin=-1), .7
    assert aa.refine(Q, prior, "kept", prior, KEYS, KEYS, score)[0] == [other]

    def broken(q, doc, *args):
        if doc is other:
            raise RuntimeError
        return score(q, doc)
    result, audit = aa.refine(Q, prior, "kept", prior, KEYS, KEYS, broken)
    assert result == prior and audit.reason == "reader_error"


def test_recovery_requires_original_answer(monkeypatch):
    monkeypatch.setattr(aa, "can_recover", lambda *args: True)
    for span, expected in [(SPAN, [DOC]), (replace(SPAN, end=100), []),
                           (replace(SPAN, start=0, end=2), []), (replace(SPAN, confidence=.4), [])]:
        result, _ = aa.refine(Q, [], "unresolved", [DOC], KEYS, KEYS,
                              lambda *args: (.9, span, .6))
        assert result == expected


def test_recovery_respects_constraints():
    assert not aa.can_recover(Q, DOC, "unresolved", KEYS, [])
    assert not aa.can_recover("2020年年假几天？", DOC, "hard_constraint", KEYS, KEYS)
    assert not aa.can_recover(Q, DOC, "scope_conflict", KEYS, KEYS)
    assert aa.refine(Q, [], "unresolved", [], [], [])[0] == []


def test_reader_routing_and_health(client, monkeypatch):
    for key, value in dict(MODE="local", RETRIEVAL_ENGINE="bge", ENTITY_REVIEW="neural",
                           EVIDENCE_SUFFICIENCY=True).items():
        monkeypatch.setattr(config, key, value)
    monkeypatch.setattr(local, "rank_candidates", lambda *a, **kw: [DOC])
    monkeypatch.setattr(sufficiency, "decide", lambda *a: ([DOC], "kept"))
    monkeypatch.setattr(aa, "decide", lambda *a: ([], aa.Audit("unanswerable")))
    hit = Hit(**DOC.model_dump(), rank=1, score=1.)
    hits = SearchOut(request_id="test", bm25=[hit], vector=[hit])
    for enabled in (False, True):
        monkeypatch.setattr(config, "ANSWERABILITY_REVIEW", enabled)
        assert client.get("/api/health").json()["answerability_review"] is enabled
        assert local.rerank(Q, [DOC], hits=hits) == ([] if enabled else [DOC])


def test_recovery_does_not_borrow_a_neighbours_date(monkeypatch):
    obj = DOC.model_copy(update={"text": "南城教堂位于公园。附近有南城大桥。教堂建于1900年。"})
    monkeypatch.setattr(aa.evidence, "rejection",
                        lambda q, d, check_subject=True: "entity_missing" if check_subject else "")
    monkeypatch.setattr(aa.relevance, "conflict", lambda *args: "")
    monkeypatch.setattr(aa.sufficiency, "unsupported", lambda *args: "")
    assert not aa.can_recover("南城大桥兴建于何时？", obj, "unresolved", KEYS, KEYS)


def test_approval_range_protection():
    q = "请假两天部门经理也要批吗？"
    obj = DOC.model_copy(update={"text": "请假不超过2天由主管审批，超过2天由部门经理审批。"})
    selected, audit = aa.refine(q, [obj], "kept", [obj], KEYS, KEYS,
                                lambda *a: (.01, replace(SPAN, margin=-2), .6))
    assert selected == [obj] and audit.reason == "approval_rule"
    assert not aa.approval_rule(q, obj.text.replace("2天", "12天"))
    assert not aa.approval_rule(q.replace("两天", "十二天"), obj.text)
    assert not aa.approval_rule(q.replace("部门经理", "总经理"), obj.text)


@pytest.mark.skipif(config.RETRIEVAL_ENGINE != "bge" or not (reader.ROOT / "model_quantized.onnx").is_file(),
                    reason="requires local BGE and reader")
def test_short_application_with_real_reader(client, monkeypatch):
    monkeypatch.setattr(config, "ANSWERABILITY_REVIEW", True)
    monkeypatch.setattr(config, "ENTITY_REVIEW", "neural")
    for question in ("年假申请", "如何申请年假？"):
        reply = client.post("/api/chat", json={"kb_id": "hr", "question": question}).json()
        assert reply["status"] == "answered" and reply["rounds"] == 1
        assert [c["chunk_id"] for c in reply["citations"]] == ["hr-17"]
    reply = client.post("/api/chat", json={"kb_id": "fixture", "question": "年假申请要提前几天？"}).json()
    assert reply["status"] == "refused" and not reply["citations"]


@pytest.mark.parametrize("question", [
    "年假申请提前几天？", "取消年假申请", "是否允许申请", "如何申请", "试用期年假申请", "年假申请由谁审批？",
])
def test_reading_question_preserves_conditions(question):
    assert aa.reading_question(question) == question


def test_only_reader_gets_expanded_question(monkeypatch):
    seen = []
    def read(q, text):
        seen.append((q, text))
        return SPAN
    monkeypatch.setattr(reader, "read", read)
    aa.assess("年假申请", DOC, KEYS, KEYS, aa.load_weights())
    assert seen == [("如何申请年假？", DOC.text)]
    assert aa.reading_question("调休申请") == "如何申请调休？"

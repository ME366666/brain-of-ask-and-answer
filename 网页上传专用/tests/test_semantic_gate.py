import pytest
import numpy as np

from backend.app import config
from backend.app.ai import semantic_gate as gate, understanding as models, local, evidence
from backend.app.ai.model_files import folder
from backend.app.schemas import Chunk

weights = all((folder(kind) / "model_quantized.onnx").exists() for kind in ("ner", "nli"))


def make_doc(text, title="资料"):
    return Chunk(tenant_id="demo", kb_id="hr", doc_id="d", chunk_id="p", title=title, text=text, location="正文")


def test_bioes_drops_partial_entities():
    tokens = ["[CLS]", "甲", "乙", "丙", "丁", "戊", "[SEP]"]
    labels = ["O", "B-PERSON", "I-PERSON", "E-PERSON", "S-LOC"]
    spans = models.decode(tokens, labels, np.eye(5)[[0, 2, 1, 3, 4, 1, 0]])
    assert [(s.text, s.label) for s in spans] == [("乙丙", "PERSON"), ("丁", "LOC")]


def test_rules_cannot_be_overridden(monkeypatch):
    def forbidden(*args):
        pytest.fail("unexpected NER call")
    monkeypatch.setattr(models, "entities", forbidden)
    doc = make_doc("北城站位于松林路，1990年开通。")
    keys = [("d", "p")]
    for question in ["决赛在哪里举行？", "北城站在2022年开通了吗？", "《云岸》的作者是谁？"]:
        assert not gate.decide(question, [doc], 1, keys, keys)[0]
    assert gate.decide("北城站在哪里？", [doc], 1, keys, keys)[0] == [doc]


def test_nli_contradiction_and_failure(monkeypatch):
    doc = make_doc("海蓝鱼栖息于深海，春季产卵。")
    q = "海蓝鱼比较喜欢在哪里产卵？"
    keys = [("d", "p")]
    monkeypatch.setattr(models, "entities", lambda question: [])
    monkeypatch.setattr(models, "infer", lambda *args: models.Inference(.1, .1, .8))
    assert gate.decide(q, [doc], 1, keys, keys)[1].reason == "insufficient_nli"
    assert gate.decide(q, [doc], 1, keys, [("other", "p")])[1].reason == "insufficient_agreement"
    def broken(*args):
        raise OSError("inference failed")
    monkeypatch.setattr(models, "infer", broken)
    picked, result = gate.decide(q, [doc], 1, keys, keys)
    assert not picked and result.reason == "model_error"


def test_unattributed_work_requires_metadata():
    q = "云上街在什么时期连载？"
    text = "这部小说从五月到九月连载。"
    anonymous = make_doc(text)
    keys = [("d", "p")]
    assert gate.review(q, anonymous, []).reason == "unresolved"
    titled = make_doc(text, "《云上街》")
    assert gate.decide(q, [titled], 1, keys, keys)[0] == [titled]


def test_compared_names_must_both_be_grounded():
    q = "青叶鱼和红叶鱼之间的区别是什么？"
    other = make_doc("青叶鱼比蓝叶鱼更长。")
    assert gate.review(q, other, [models.Span("青叶鱼", "PRODUCT", .99)]).reason == "unresolved"
    assert gate.structured_claim(evidence.compact(q), make_doc("青叶鱼比红叶鱼更长。"))[1] == "pair"
    assert gate.grounded_name("北岸大学", [models.Span("岸大学", "ORG", .99)], "岸大学") == ("", "")


def test_fronted_time_needs_claim_and_date():
    q = evidence.compact("何年提出城市绿道改造计划？")
    for text in ("提出城市绿道改造计划。", "2017年提出城市公园改造计划。"):
        assert gate.structured_claim(q, make_doc(text)) is None
    assert gate.structured_claim(q, make_doc("2017年提出城市绿道改造计划。"))[1] == "date"


@pytest.mark.skipif(not weights or config.RETRIEVAL_ENGINE != "bge", reason="local NER / NLI and BGE required")
def test_real_ner_and_nli():
    spans = models.entities("李雷在北京大学读书。")
    assert ("北京大学", "ORG") in [(s.text, s.label) for s in spans]
    positive = models.infer("这家图书馆每天开放。", "这家图书馆每天开放。")
    assert positive.entailment > positive.contradiction


@pytest.mark.skipif(not weights or config.RETRIEVAL_ENGINE != "bge", reason="optional BGE models")
def test_previous_five_end_to_end(client, monkeypatch):
    pytest.importorskip("duckdb")
    from scripts.entity_split import PARQUET, split
    if not PARQUET.exists():
        pytest.skip("requires local CMRC")
    texts, cases = split(4)
    docs = [make_doc(t).model_copy(update={"doc_id": str(i), "chunk_id": str(i)})
            for i, t in enumerate(texts)]
    monkeypatch.setattr(local, "corpus", lambda: docs)
    monkeypatch.setattr(config, "HYDE_MODE", "off")
    monkeypatch.setattr(config, "ENTITY_REVIEW", "neural")
    monkeypatch.setattr(config, "EVIDENCE_CALIBRATION", True)
    # 与本地长文档演示入口一致。默认 512 字不足以完整引用 CMRC 文段。
    monkeypatch.setattr(config, "ROUND_LIMIT", 1200)
    for i in [26, 37, 40, 46, 47]:
        _, q, gold, _ = cases[i]
        assert evidence.rejection(q, docs[i]) == "entity_missing"
        response = client.post("/api/chat", json={"question": q, "kb_id": "hr"}).json()
        if i == 40:
            assert response["status"] == "refused" and response["citations"] == []
            assert not evidence.rejection(q, docs[i].model_copy(update={"title": "《剑客生涯》"}))
        else:
            assert response["status"] == "answered"
            assert response["citations"] == [docs[int(gold)].model_dump()]

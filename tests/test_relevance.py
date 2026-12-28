from dataclasses import replace

import pytest

from backend.app.ai import relevance as rel, understanding as model
from backend.app.schemas import Chunk


def chunk(text):
    return Chunk(tenant_id="demo", kb_id="hr", doc_id="1", chunk_id="1",
                 title="资料", text=text, location="正文")


def test_calibration_is_monotone():
    weak = rel.Signals(.25, .25, ("南山",), model.Inference(.05,.55,.40))
    strong = replace(weak, nli=model.Inference(.9,.05,.05))
    assert 0 < rel.confidence(weak) < rel.confidence(strong) < rel.threshold(strong)
    assert rel.confidence(replace(weak, missing=(), coverage=.8, agreement=1)) > .85


@pytest.mark.parametrize("q,body,reason", [
    ("蓝尾龙的化石发现于哪里？", "红尾龙（学名：甲）的化石发现于南方。", "different_entity"),
    ("蓝尾龙的化石发现于哪里？", "红尾兽（学名：甲）的化石发现于南方。", "different_taxon"),
    ("北山镇的面积是多少？", "南山镇是高原地区的乡镇。", "different_entity"),
    ("北山镇的面积是多少？", "南山镇是原北山镇，面积五平方公里。", ""),
    ("桂林第一中学的地址在哪里？", "桂林市第一中学，位于城区。", ""),
    ("蓝尾龙的化石发现于哪里？", "蓝尾龙（学名：甲）的化石发现于南方。", ""),
    ("2019年1月2日是什么日子？", "2019年11月2日开幕。", "date_unbound"),
    ("2019年1月2日是什么日子？", "2019-01-02 开幕。", ""),
    ("亚运会皮划艇比赛在哪里举办？", "亚运会射箭比赛在场馆举行。", "event_unbound"),
    ("本届赛事耗资多少欧元？", "共计150场比赛。", "currency_missing"),
])
def test_explicit_constraints(q, body, reason):
    assert rel.conflict(q, chunk(body)) == reason


def test_nli_cannot_override_missing_subject(monkeypatch):
    fish = chunk("红尾鱼喜欢吃水草。")
    monkeypatch.setattr(model, "entities", lambda q: [])
    monkeypatch.setattr(model, "infer", lambda *args: model.Inference(.9,.05,.05))
    chosen, audit = rel.decide("白尾鱼喜欢吃什么？", [fish], 1, [], [])
    assert not chosen and "白尾鱼" in audit.signals.missing


def test_foreign_middle_name(monkeypatch):
    doc = chunk("米歇尔·安德烈·杜兰是作家。")
    monkeypatch.setattr(model, "entities", lambda q: [model.Span("米歇尔杜兰","PERSON",.95)])
    monkeypatch.setattr(model, "infer", lambda *args: model.Inference(.8,.1,.1))
    assert not rel.measure("米歇尔·杜兰的职业是什么？", doc, [], []).missing


def test_shared_suffix_keeps_both_entities(monkeypatch):
    monkeypatch.setattr(model, "entities", lambda q: [model.Span("甲国代表队","ORG",.98)])
    monkeypatch.setattr(model, "infer", lambda *args: model.Inference(.8,.1,.1))
    q = "甲国代表队拿到几枚金牌？"
    assert not rel.measure(q, chunk("甲国和乙国代表队参赛。"), [], []).missing
    assert rel.measure(q, chunk("乙国和丙国代表队参赛。"), [], []).missing


def test_identifier_is_not_a_substring():
    assert rel.conflict("ABC系统有几种类型？", chunk("XABC系统分三类。")) == "identifier_missing"
    assert not rel.conflict("ABC系统有几种类型？", chunk("ABC系统分三类。"))


def test_model_failure_never_admits_document(monkeypatch):
    def broken(q):
        raise RuntimeError("offline")
    monkeypatch.setattr(model, "entities", broken)
    result, audit = rel.decide("年假有几天？", [chunk("年假有五天。")], 1, [], [])
    assert not result and audit.reason == "model_error"


def test_paraphrase_with_weak_ranking(monkeypatch):
    doc = chunk("乐团目前出了3张作品。")
    signals = rel.Signals(.14,.375,(),model.Inference(.04,.93,.03))
    monkeypatch.setattr(rel, "measure", lambda *args: signals)
    assert rel.decide("目前该乐队已经出过的专辑有几张？", [doc], 1, [], [])[0] == [doc]

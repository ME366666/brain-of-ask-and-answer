import pytest

from backend.app import config
from backend.app.ai import local, relevance, sufficiency as gate
from backend.app.schemas import Chunk, Hit, SearchOut


def doc(text, key="p"):
    return Chunk(tenant_id="demo", kb_id="hr", doc_id="d", chunk_id=key,
                 title="资料", text=text, location="正文")


@pytest.mark.parametrize("question, passage, reason", [
    ("秋季联赛最后一场比赛是什么？", "这场比赛是秋季联赛的第一场比赛。", "ordinal_conflict"),
    ("全镇面积多大？", "水稻种植面积达到三千亩。", "scope_conflict"),
    ("全镇面积多大？", "全镇面积五十平方公里，水稻种植面积三千亩。", ""),
    ("张明是谁的儿子？", "张林是张明与夫人李静的儿子。", "kinship_direction"),
    ("张明是谁的儿子？", "家庭关系中，张明是张强的儿子。", ""),
    ("青石山寺位于哪里？", "青山寺位于东郊，附近还有青石山寺、白塔寺。", "location_not_bound"),
    ("青石山寺位于哪里？", "青山寺在东郊。青石山寺位于西郊。", ""),
    ("电影《归舟》以哪儿为背景？", "《再出发》是《归舟》的续集，以古代边塞为背景。", "different_work"),
    ("两种镜头的区别在哪里？", "两种镜头的区别在于光圈。", ""),
    ("这座岛屿名称的由来？", "明月湖因湖形得名。", "referent_type"),
    ("临江县撤销前总人口有多少？", "清水县撤销前总人口有三十万人。", "subject_absent"),
    ("什么是矩阵系统？", "矩阵系统是一种数学结构。", ""),
    ("蓝尾鱼有哪些天敌？", "蓝尾鱼的体长为二十厘米。", "attribute_absent"),
    ("蓝尾鱼有哪些天敌？", "蓝尾鱼经常被海鸟捕食。", ""),
    ("清泉镇的面积是多少？", "清泉镇约有两百户。", "attribute_absent"),
    ("林东是谁？", "今年只有林东使用这种设备。", "identity_unbound"),
    ("林东是谁？", "今年只有物理学家林东使用这种设备。", ""),
    ("陈明的父亲喜欢什么？", "陈强的父亲陈明爱好绘画。", "kinship_direction"),
    ("陈明的父亲喜欢什么？", "陈明的父亲陈强爱好绘画。", ""),
    ("《归途》的作者是谁？", "学生们一起踏上归途。", "role_missing"),
    ("《归途》的作者是谁？", "作者张三在春天写了《归途》。", ""),
    ("银鳞鱼能否食用？", "长尾银鳞鱼（学名：甲）可以食用。", "taxon_suffix"),
    ("银鳞鱼能否食用？", "银鳞鱼（学名：甲）可以食用。", ""),
    ("2010年，北区联赛接收什么球队？", "2010年，东区联赛扩招。", "event_name"),
    ("第一颗矮行星是什么？", "第一颗矮行星是甲。", ""),
    ("故事的主要舞台在哪？", "本文故事的主要舞台是在南京。", ""),
    ("林东是谁？", "影片主角小李（林东 饰）住在海边。", ""),
    ("《归舟》的导演是谁？", "《归舟》是张明自导自演的一部影片。", ""),
    ("《归舟》的导演是谁？", "《归舟》由张明执导。", ""),
    ("2010年至2011年北区联赛何时开始？", "北区联赛在2010年秋季开始。", ""),
])
def test_evidence_binding(question, passage, reason):
    assert gate.unsupported(question, doc(passage)) == reason


def test_location_rule_is_not_bypassed():
    station = doc("青木车站是该地唯一的铁路车站。")
    keys = [("d","p")]
    baseline = relevance.Audit("other_rule")
    check = lambda q, v: gate.refine(q, [], baseline, [station], keys, v)[0]
    assert not check("青木车站在哪里？", keys)
    assert not check("青木车站的特殊性体现在哪里？", [])
    assert check("青木车站的特殊性体现在哪里？", keys) == [station]


def test_gate_is_opt_in_and_checks_each_candidate(monkeypatch):
    # 单独测试充分性检查的开关，隔离下游阅读器。
    monkeypatch.setattr(config, "ANSWERABILITY_REVIEW", False)
    bad = doc("全市仅有水田种植面积七亩。")
    good = doc("全市面积为三十平方公里。", "q")
    monkeypatch.setattr(config, "MODE", "local")
    monkeypatch.setattr(config, "RETRIEVAL_ENGINE", "bge")
    monkeypatch.setattr(config, "ENTITY_REVIEW", "neural")
    monkeypatch.setattr(config, "EVIDENCE_CALIBRATION", True)
    monkeypatch.setattr(config, "GENERATION", "deepseek")
    monkeypatch.setattr(local, "rank_candidates", lambda *a, **kw: [bad,good])
    monkeypatch.setattr(relevance, "decide", lambda *a: ([bad,good], relevance.Audit("kept")))
    ranked = [Hit(**item.model_dump(), rank=i, score=1/i) for i,item in enumerate([bad,good],1)]
    hits = SearchOut(bm25=ranked, vector=ranked, request_id="demo")
    for enabled, expected in [(False,[bad,good]), (True,[good])]:
        monkeypatch.setattr(config, "EVIDENCE_SUFFICIENCY", enabled)
        assert local.rerank("全市面积多大？", [bad,good], hits=hits) == expected

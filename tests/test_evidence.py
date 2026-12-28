"""上轮公开集只作回归，新集不参与规则开发。"""
import pytest

from backend.app import config
from backend.app.ai import local
from backend.app.ai.evidence import rejection, select
from backend.app.schemas import Chunk


def chunk(text, title="指南"):
    return Chunk(tenant_id="demo", kb_id="hr", doc_id="1", chunk_id="1",
                 text=text, title=title, location="正文")


@pytest.mark.parametrize("q,wrong,right", [
    ("青禾站在哪里？", "新青禾站位于南区。", "青禾车站位于开发区北路。"),
    ("青禾站在哪里？", "河岸站位于南区，邻近青禾站。", "青禾车站位于开发区北路。"),
    ("青禾站的地址是什么？", "青禾站是铁路站。柳林站位于新城。", "青禾站，位于星海路。"),
    ("青禾站是哪两条线路的换乘站？", "青禾站可换乘1号线。", "青禾站是1号线与2号线的换乘站。"),
    ("星河杯决赛在哪里举行？", "星河杯预赛在上海举行。大地杯决赛在苏州举行。", "星河杯决赛在杭州举行。"),
    ("《蓝湖》的作者是谁？", "《青湖》的作者是林夏。", "《蓝湖》的作者是林夏。"),
    ("北林学院哪年成立？", "北林学院的办学历史悠久。", "北林学院于1998年成立。"),
])
def test_binding_and_fallback(q, wrong, right):
    docs = [chunk(wrong), chunk(right)]
    assert rejection(q, docs[0])
    assert not rejection(q, docs[1])
    assert select(q, docs, 2) == [docs[1]]
    assert docs[0].text == wrong


def test_no_guess_for_generic_event():
    assert rejection("决赛在哪里举行？", chunk("星河杯决赛在杭州举行。")) == "event_unspecified"


def previous():
    pytest.importorskip("duckdb")
    from scripts.heldout import PARQUET, sample
    if not PARQUET.exists():
        pytest.skip("requires local CMRC validation split")
    return sample()


def test_previous_positives():
    texts, cases = previous()
    assert len(cases) == 80
    for key, q, gold in cases:
        if gold is not None:
            assert not rejection(q, chunk(texts[int(gold)], "资料")), key


@pytest.mark.skipif(config.RETRIEVAL_ENGINE != "bge", reason="requires local BGE")
def test_previous_misses_api(client, monkeypatch):
    texts, cases = previous()
    docs = [chunk(t, "资料").model_copy(update={"doc_id": str(i), "chunk_id": str(i)})
            for i, t in enumerate(texts)]
    monkeypatch.setattr(local, "corpus", lambda: docs)
    monkeypatch.setattr(config, "HYDE_MODE", "off")
    questions = {k: q for k, q, _ in cases}
    for key in ["DEV_545_QUERY_3", "DEV_297_QUERY_0", "DEV_511_QUERY_0"]:
        result = client.post("/api/chat", json={"question": questions[key], "kb_id": "hr"}).json()
        assert (result["status"], result["citations"]) == ("refused", []), key

@pytest.mark.parametrize("question,wrong,right", [
    ("青石塔主要供奉的是谁？", "青石桥供奉水神。", "青石塔主奉文昌帝君。"),
    ("青石文明关于陶器的习俗主要有什么作用？", "邻国文明重视陶器。", "青石文明烧制陶器用于祭祀。"),
    ("林岩于2018年就读哪所大学？", "林岩于2012年就读海滨大学。", "林岩于2017至2019年就读海滨大学。"),
    ("蓝角鱼一般生活在什么地形中？", "海鲈一般生活在近海。", "蓝角鱼栖息于礁石缝隙。"),
    ("青叶树通常生长在哪里？", "白叶树多见于山地。", "青叶树多见于低海拔林地。"),
    ("蓝角鱼分布在什么海域？", "红角鱼分布在近海。", "蓝角鱼分布在东海。"),
    ("青禾站的地址在哪里？", "青禾站地址待定。", "青禾站，本站位于北区。"),
])
def test_scope_and_date(question, wrong, right):
    assert rejection(question, chunk(wrong))
    assert not rejection(question, chunk(right))


def test_generic_word_is_not_a_name():
    assert not rejection("学校的 WiFi 用什么账号登录？", chunk("校内无线网络使用统一身份认证账号连接。"))


@pytest.mark.parametrize("question,right,wrong", [
    ("孩子未满两岁夫妻可以休几日", "子女未满2周岁可享育儿假七日。", "子女未满3岁可享育儿假七日。"),
    ("领证后可以休几天", "领证可享婚假五天。", "领证时提交婚假申请。"),
    ("孩子未满两岁夫妻可以休几日", "孩子未满两岁可享育儿假七日。", "夫妻可享婚假三天。"),
    ("实习工资下限是什么", "实习工资不得低于最低标准。", "实习工资按月发放。"),
    ("实习工资最低保障是什么", "实习工资不低于当地最低工资。", "试用期工资不低于当地最低工资。"),
])
def test_leave_duration_and_salary_floor(question, right, wrong):
    assert local.rerank(question, [chunk(right)])
    assert not local.rerank(question, [chunk(wrong)])

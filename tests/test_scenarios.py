import pytest
from test_dialogue import ask, offline


def test_trip(client):
    def send(text, prev=None):
        return ask(client, text, prev, "enterprise")
    a = send("我是普通员工，去北京出差5晚，每晚住宿600元，能报销多少钱？")
    assert "2500 元" in a["answer"] and "500 元" in a["answer"]
    b = send("如果我是经理呢？", a)
    assert "3000 元" in b["answer"] and "标准内" in b["answer"]
    c = send("再住两晚", b)
    assert "4200 元" in c["answer"]
    assert "3600 元" in send("少一晚呢？", c)["answer"]


def test_balance(client):
    a = ask(client,"我工龄12年，司龄3年，年假多少天？")
    b = ask(client,"那我已经休了5天呢？", a)
    assert "剩余 9 天" in b["answer"]
    c = ask(client,"那10天呢？",b)
    assert "还差 1 天" in c["answer"]


@pytest.mark.parametrize("city,role,cap", [
    ("北京","普通员工",500), ("上海","经理",700), ("广州","总监",1000),
    ("二类城市","普通员工",400), ("二类城市","主管",550),
    ("三类城市","经理",400), ("三类城市","总监",600),
    ("县城","主管",300), ("乡镇","总监",450), ("深圳","普通员工",500)])
@pytest.mark.parametrize("nights", [1,2,5,7,12,30])
@pytest.mark.parametrize("delta", [-100,-1,0,1,100])
def test_tariffs(client,city,role,cap,nights,delta):
    a = ask(client,f"{role}去{city}出差住{nights}晚，每晚{cap+delta}元",kb="enterprise")
    assert a["status"]=="answered" and a["citations"]
    assert f"标准内金额　{min(cap,cap+delta)*nights} 元" in a["answer"]
    assert f"超出标准　{max(delta,0)*nights} 元" in a["answer"]


def test_guidance(client):
    reply = ask(client, "你好")
    assert reply["agent"]["outcome"] == "guide" and not reply["citations"]
    first = ask(client,"普通员工去北京住5晚，每晚600元",kb="enterprise")
    assert "住宿晚数" in ask(client,"少一天", first,"enterprise")["answer"]
    assert "2500 元" not in ask(client,"普通员工去北京住5晚，每晚600元")["answer"]

"""Offline tests against the actual enterprise library, through authenticated chat and citations."""
import argparse
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
# Gold evidence is located by source section/row, never by search rank or generated answer.
CASES = [
    ("普通员工去北京出差住宿上限是多少？", "普通员工：500 元"),
    ("二类城市出差伙食补贴是多少？", "伙食补贴：100 元"),
    ("经理去深圳住宿每晚限额多少", "经理/主管：700 元"),
    ("员工在县城住宿标准是多少", "普通员工：220 元"),
    ("总监出差在省会城市住宿能报多少", "总监及以上：800 元"),
    ("三类城市的杂费补贴是多少", "杂费补贴：20 元"),
    ("普通员工坐火车能报什么座位？", "火车：二等座", "每日限额 80 元"),
    ("单笔报销 2600 元由谁审批？", "审批人：分管副总"),
    ("出差申请去哪里提交？", "OA 系统提交出差申请"),
    ("紧急出差多久内补交申请？", "出发后 1 个工作日"),
    ("出差5天谁审批？", "3 天以上至 7 天"),
    ("跨年度报销最晚什么时候提交？", "次年 1 月 15 日"),
    ("打车费能只用支付截图报销吗？", "行程单而非仅支付截图"),
    ("每月固定付款日是哪几天？", "25 日为固定付款日"),
    ("出差预借款上限是多少？", "预计费用的 80%"),
    ("RS485 终端电阻是多少？", "120Ω"),
    ("LAN1 和 LAN2 分别是什么口？", "LAN1 为管理口"),
    ("接地电阻的验收标准是什么？", "不大于 4Ω","接地电阻测试仪"),
    ("重启恢复验收需要多长时间？", "90 秒内采集自动恢复"),
    ("网关安装前的环境温度要求？", "长期不超过 60℃"),
    ("季度维护有哪些工作？", "复紧电源与串口端子"),
    ("月度维护时怎么检查存储空间？", "是否低于 20%"),
    ("安装天线为什么要伸出金属柜体？", "信号衰减 10dB"),
    ("网关设备频繁重启如何排查？","边缘模型数量是否超过 3 个"),
    ("GTE-3000S 整机质保多长时间？","24 个月"),
    ("单独购买的备件保修多久？","签收之日起保修 6 个月"),
    ("电源适配器的保修期是多少？","配件的保修期为 12 个月"),
    ("质保期外寄修运费谁承担？","客户承担寄出运费"),
    ("远程支持多久响应？","2 小时内响应"),
    ("省会上门服务多久到达？","24 小时内到达"),
    ("借用备机的期限是多久？","最长 15 天"),
    ("有偿维修后部件保修多久？","维修完成之日起保修 3 个月"),
    ("检测后确认无故障要收多少钱？","检测费 200 元"),
    ("GTE-2000 停产后支持到什么时候？","2026 年 12 月 31 日"),
    ("未授权第三方软件导致故障能免费保修吗？","未经授权的第三方软件"),
    ("ERR-5021 怎么处理？整机质保多久？","故障代码：ERR-5021","24 个月"),
    ("ERR-3011 的触发条件是什么？RS485 终端电阻是多少？","故障代码：ERR-3011","120Ω"),
    ("上海的普通员工住宿标准？上门服务多久到达？","普通员工：500 元","24 小时内到达"),
    ("err3011怎么解决", "故障代码：ERR-3011"),
    ("SYS灯快闪是什么原因？","状态：快速闪烁"),
    ("NET 慢闪是什么意思？","状态：慢闪"),
    ("ERR-9999 怎么处理？",),
    ("ERR-30110 的触发条件是什么？",),
    ("GTE-9999的质保期是多久？",),
    ("一类城市出差的宠物托运补贴是多少？",),
    ("北京出差住宿可以带家属吗？",),
    ("设备默认密码是什么？",),
    ("婚假有多少天？",),
    ("火星到地球有多远？",),
    ("GTE-3000 的重量是多少？",),
    ("GTE-3000支持 WiFi 7 吗？",),
    ("设备发生火灾是否提供免费保修？","不属于免费保修","火灾"),
    ("北京出差员工住宿标准和伙食补贴是多少？","普通员工：500 元","伙食补贴：120 元"),
    ("ERR-3011 和 ERR-3012 有何区别？","故障代码：ERR-3011","故障代码：ERR-3012"),
    ("GTE-3000 保修多久？备机能借几天？","24 个月","最长 15 天"),
    ("GTE-3000 的保修期和备机期限分别是多少？","24 个月","最长 15 天"),
    ("ERR-3011 的维修价格？",),
    ("出差报销的客服电话是多少？",),
]


def run(neural=False):
    os.environ.update(QA_PROFILE="offline", QA_AGENTIC="on", SEARCH_MODE="local", ENTITY_REVIEW="rules", QA_ALLOW_DEMO="1",
                      GENERATION_MODE="extract", VECTOR_STORE="sqlite", DB_URL="sqlite://:memory:",
                      RETRIEVAL_ENGINE="bge" if neural else "baseline", HYDE_MODE="qwen" if neural else "off",
                      LANGSMITH_TRACING="false", LANGCHAIN_TRACING_V2="false")
    from backend.app import config
    from backend.app.main import app
    assert config.GENERATION=="extract" and config.AGENTIC
    tests = [(q, gold, None) for q,*gold in CASES]
    sources = json.loads((ROOT/"knowledge/enterprise.json").read_text(encoding="utf8"))
    for entry in sources:
        if not entry["title"].endswith(".xlsx"):
            continue
        fields = dict(item.split("：",1) for item in entry["text"].split(" | "))
        if "故障代码" in fields:
            query = fields["故障代码"] + " 的触发条件是什么，如何处理？"
        else:
            query = fields["指示灯"]+"灯"+fields["状态"]+"是什么意思？"
        tests.append((query,[entry["text"]],entry["location"]))
    assert len(tests)==len(CASES)+32
    failures = 0
    with TemporaryDirectory() as temp, TestClient(app,headers={"Authorization":"Bearer demo-alice"}) as c:
        config.LOCAL_CORPUS = Path(temp)/"empty.json"
        assert any(row["id"]=="enterprise" for row in c.get("/api/knowledge-bases").json())
        for i,(q,gold,loc) in enumerate(tests,1):
            r=c.post("/api/chat",json={"question":q,"kb_id":"enterprise"})
            r.raise_for_status()
            a=r.json()
            assert a["agent"]["calls"]==0 and a["trace"].count("retrieve")==a["rounds"]<=3
            for j,ref in enumerate(a["citations"],1):
                assert ref in sources and ref["kb_id"]=="enterprise"
                link=f"/api/citations/{a['request_id']}/{j}"
                assert c.get(link).json()==ref
                assert c.get(link, headers={"Authorization":"Bearer demo-bob"}).status_code==404
                assert ref["text"] in a["answer"]
            ok = (a["status"]==("answered" if gold else "refused")
                  and all(term in a["answer"] for term in gold)
                  and bool(a["citations"])==bool(gold) and a["agent"]["outcome"]!="partial"
                  and (not loc or [r["location"] for r in a["citations"]]==[loc]))
            if not ok:
                failures+=1
                print(i,q,a["agent"]["outcome"], [x["location"] for x in a["citations"]],flush=True)
            if i%10==0: print("checked",i,flush=True)
    print("enterprise",len(tests)-failures,"/",len(tests),flush=True)
    return int(bool(failures))


if __name__ == "__main__":
    cli=argparse.ArgumentParser()
    cli.add_argument("--neural", action="store_true")
    raise SystemExit(run(cli.parse_args().neural))

import json
from backend.app import config, validation
from backend.app.retrieval import local_search, rrf
from backend.app.schemas import SearchIn

def ask(client, question, kb="hr", **extra):
    r = client.post("/api/chat", json=dict(question=question, kb_id=kb, **extra))
    assert r.status_code == 200, r.text
    return r.json()

def test_us01_03(client):
    assert client.get("/api/knowledge-bases", headers={"Authorization":"Bearer expired"}).status_code == 401
    assert {k["id"] for k in client.get("/api/knowledge-bases").json()} == {"hr","fixture","enterprise"}
    assert client.post("/api/chat", json={"question":"年假", "kb_id":"sandbox"}).status_code == 403
    assert client.post("/api/chat", json={"question":"年假", "kb_id":"hr","tenant_id":"other"}).status_code==422

def test_us08_09(client):
    assert client.post("/api/chat", json={"question":"  \n","kb_id":"hr"}).status_code==422
    a=ask(client,"年假怎么请")
    rows=client.get("/api/sessions/"+a["session_id"]+"/messages").json()
    assert len(rows)==1 and rows[0]["question"]=="年假怎么请"

def test_us14_15():
    def run(query):
        return local_search(SearchIn(request_id="x",tenant_id="demo",user_id="alice",kb_id="hr",query=query))
    assert "hr-17" in [c.chunk_id for c in run("年假申请").bm25[:5]]
    hits=run("请年休假要走什么流程")
    assert "hr-17" in [c.chunk_id for c in hits.vector[:5]]
    assert all(c.kb_id=="hr" and c.tenant_id=="demo" for c in hits.vector+hits.bm25)
    order=[c.chunk_id for c in rrf(hits)]
    for h in hits.bm25 + hits.vector:
        h.score=500-h.score
    assert [c.chunk_id for c in rrf(hits)] == order and len(set(order))==len(order)

def test_us20_and_followup(client):
    a=ask(client,"试用期员工如何申请年假？","fixture")
    assert "提交申请，主管审批" in a["answer"]
    b=ask(client,"他们要提前几天申请？","fixture",session_id=a["session_id"])
    assert b["status"]=="refused" and not b["citations"] and b["rounds"]==3
    c=ask(client,"年假提前几天申请？")
    assert "5 个工作日" in c["answer"] and c["citations"][0]["location"]=="第十九条"

def test_us21(client):
    r=ask(client,"模拟超时")
    assert r["status"]=="timeout" and r["trace"]==["rewrite","retrieve","fallback"]
    r=ask(client,"OA 页面是什么颜色？")
    assert r["status"]=="refused" and not r["citations"]

def test_us26_27_and_isolation(client):
    a=ask(client,"漏打卡怎么补卡？")
    url="/api/citations/"+a["request_id"]+"/1"
    assert client.get(url).json()==a["citations"][0]
    assert "第二条"==a["citations"][0]["location"]
    for token in ["demo-bob","demo-other"]:
        headers={"Authorization":"Bearer "+token}
        assert client.get(url,headers=headers).status_code==404
        assert client.get("/api/sessions/"+a["session_id"]+"/messages",headers=headers).status_code==404

def packets(client,q):
    text=client.post("/api/chat/stream",json={"kb_id":"hr","question":q}).text
    return [(p.splitlines()[0][7:],json.loads(p.splitlines()[1][6:])) for p in text.strip().split("\n\n")]

def test_stream(client):
    events=packets(client,"年假提前几天申请")
    assert events[-1][0]=="done"
    assert next(x for x in events if x[0]=="progress" and x[1]["node"]=="verify")
    i=next(i for i,x in enumerate(events) if x[0]=="delta")
    assert events[i-1][1]["node"]=="verify"
    assert "".join(v["text"] for k,v in events if k=="delta")==events[-1][1]["answer"]

def test_no_draft(client,monkeypatch):
    monkeypatch.setattr(validation,"supported",lambda draft,evidence:False)
    data=packets(client,"年假提前几天申请")
    assert not any(k=="delta" for k,_ in data)
    assert data[-1][1]["rounds"]==3 and "5 个工作日" not in str(data)

def test_budget(client,monkeypatch):
    monkeypatch.setattr(config,"TOTAL_LIMIT",1)
    a=ask(client,"年假提前几天申请")
    assert a["status"]=="budget" and a["rounds"]==1 and a["citations"]==[]

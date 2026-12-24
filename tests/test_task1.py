import json
import httpx
from fastapi.testclient import TestClient
from backend.app import config, retrieval
from mock.task1 import app

def test_contract():
    req=json.loads((config.ROOT/"contracts/task1.request.json").read_text(encoding="utf8"))
    expected=json.loads((config.ROOT/"contracts/task1.response.json").read_text(encoding="utf8"))
    with TestClient(app) as c:
        assert c.post("/v1/retrieve",json=req).status_code==401
        headers={"Authorization":"Bearer local-adapter"}
        r=c.post("/v1/retrieve",json=req,headers=headers)
        assert r.json()==expected
        req["kb_id"]="sandbox"
        assert c.post("/v1/retrieve",json=req,headers=headers).status_code==403

def test_bad_scope(client,monkeypatch):
    monkeypatch.setattr(config,"MODE","http")
    async def reply(self, url, **kwargs):
        req=kwargs["json"]
        data=json.loads((config.ROOT/"contracts/task1.response.json").read_text(encoding="utf8"))
        data["request_id"]=req["request_id"]
        data["vector"][0]["tenant_id"]="foreign"
        return httpx.Response(200,json=data,request=httpx.Request("POST",url))
    monkeypatch.setattr(retrieval.httpx.AsyncClient,"post",reply)
    r=client.post("/api/chat",json={"kb_id":"hr","question":"年假提前几天申请"}).json()
    assert r["status"]=="unavailable" and not r["citations"]

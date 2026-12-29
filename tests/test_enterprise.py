"""OOXML parsing, authorized chat, provenance, multi-turn and error boundaries."""
from io import BytesIO
from zipfile import ZipFile

import pytest

from backend.app import accounts, config
from backend.app.services.documents import parse_document, DocumentError


def book(extra="", name="设备", hidden=False):
    stream=BytesIO()
    with ZipFile(stream,"w") as z:
        z.writestr("xl/workbook.xml",f'<workbook xmlns:r="urn:rel"><sheets><sheet name="{name}" r:id="one" state="{"hidden" if hidden else "visible"}"/></sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels",'<Relationships><Relationship Id="one" Type="urn:example/worksheet" Target="worksheets/sheet1.xml"/></Relationships>')
        z.writestr("xl/sharedStrings.xml",'<sst><si><t>故障代码</t></si><si><r><t>影响</t></r><r><t>采集</t></r></si></sst>')
        z.writestr("xl/worksheets/sheet1.xml",f"""<worksheet><sheetData>
            <row r="3"><c r="A3" t="s"><v>0</v></c><c r="B3" t="inlineStr"><is><t>数字</t></is></c>
            <c r="D3" t="s"><v>1</v></c></row>
            <row r="8"><c r="A8" t="inlineStr"><is><t>ERR-0099</t></is></c>
            <c r="D8" t="b"><v>0</v></c></row>
            <row r="9" hidden="1"><c r="A9" t="str"><v>hidden-row</v></c></row>
            <row r="10"><c r="A10" t="str"><v>ERR-0011</v></c><c r="B10"><v>0</v></c>
            <c r="D10"><f>1+1</f><v>cached-result</v></c></row>
            {extra}</sheetData></worksheet>""")
    return stream.getvalue()


def test_xlsx_types_and_gaps():
    args={"tenant_id":"demo","kb_id":"test"}
    rows,warnings=parse_document("test.XLSX",book(),**args)
    assert warnings==["formula_skipped"]
    assert len(rows)==2 and rows[0].location=="设备 · 第8行"
    assert rows[0].text=="故障代码：ERR-0099 | 影响采集：否"
    assert rows[1].text=="故障代码：ERR-0011 | 数字：0"
    assert rows==parse_document("test.XLSX",book(),**args)[0]


@pytest.mark.parametrize("payload,reason",[
    (b"not a workbook","invalid_document"),
    (book(hidden=True),"no_text"),
    (book('<row r="11"><c r="D11" t="s"><v>5000</v></c></row>'),"invalid_xlsx"),
    (book('<row r="11"><c r="XFE11"><v>1</v></c></row>'),"xlsx_too_large"),
])
def test_invalid_workbook(payload,reason):
    with pytest.raises(DocumentError,match=reason):
        parse_document("example.xlsx",payload,tenant_id="demo",kb_id="test")


@pytest.fixture(autouse=True)
def agent(monkeypatch):
    monkeypatch.setattr(config,"AGENTIC",True)
    monkeypatch.setattr(config,"GENERATION","extract")
    monkeypatch.setattr(config,"RETRIEVAL_ENGINE","baseline")


def test_upload_index_delete(client):
    login=dict(username="enterprise-test-admin",password="offline-test-only")
    uid=client.post("/api/auth/register",json=login).json()["id"]
    async def promote():
        await accounts.Account.filter(id=uid).update(role="admin")
    client.portal.call(promote)
    token=client.post("/api/auth/login",json=login).json()["access_token"]
    headers={"Authorization":"Bearer "+token}
    kb=client.post("/api/knowledge-bases",headers=headers,json={"name":"上传回归"}).json()["id"]
    url=f"/api/knowledge-bases/{kb}/documents"
    doc=client.post(url,headers=headers,files={"file":("设备.xlsx",book())})
    assert doc.status_code==202 and doc.json()["chunk_count"]==2
    body={"kb_id":kb,"question":"ERR-0099 影响采集吗？"}
    assert client.post("/api/chat",json=body).status_code==403
    answer=client.post("/api/chat",headers=headers,json=body).json()
    assert "影响采集：否" in answer["answer"]
    rid=answer["request_id"]
    link=f"/api/citations/{rid}/1"
    assert client.get(link,headers=headers).json()["location"]=="设备 · 第8行"
    assert client.delete(url+"/"+doc.json()["id"],headers=headers).status_code==204
    assert client.get(link,headers=headers).status_code==404
    assert client.post("/api/chat",headers=headers,json=body).json()["status"]=="refused"


def test_agent_followup_and_scope(client):
    def ask(q,sid=None):
        reply=client.post("/api/chat",json=dict(kb_id="enterprise",question=q,session_id=sid))
        assert reply.status_code==200
        return reply.json()
    a=ask("ERR-3011 是什么意思？")
    b=ask("那它影响采集吗？",a["session_id"])
    assert b["citations"]==a["citations"] and "是否影响采集：部分" in b["answer"]
    assert "已结合上文" in b["agent"]["steps"][0]["detail"]
    assert "ERR-3012" in ask("ERR-3012 的触发条件",a["session_id"])["answer"]
    assert client.post("/api/chat",json=dict(kb_id="hr",question="这是什么？",session_id=a["session_id"])).status_code==409
    link="/api/citations/"+b["request_id"]+"/1?context=true"
    data=client.get(link).json()
    assert data["location"]=="故障代码 · 第7行"
    assert all(p["doc_id"]==data["doc_id"] for p in data["passages"])
    assert client.get(link,headers={"Authorization":"Bearer demo-other"}).status_code==404
    assert client.post("/api/chat",json=dict(kb_id="enterprise",question="ERR-3011"),headers={"Authorization":"Bearer demo-bob"}).status_code==403


def test_partial_only_supported_parts(client):
    a=client.post("/api/chat",json={"kb_id":"enterprise","question":"ERR-5021 怎么处理？ERR-9999 怎么处理？"}).json()
    assert a["agent"]["outcome"]=="partial" and len(a["citations"])==1
    assert "故障代码：ERR-5021" in a["answer"] and "尚无充分依据" in a["answer"]
    assert "ERR-9999" not in str(a["citations"])


@pytest.mark.parametrize("question", ["酒店报销上限是多少？","报销5000元找谁审批？","那它影响采集吗？"])
def test_missing_condition_or_ambiguous_boundary(client,question):
    answer=client.post("/api/chat",json={"kb_id":"enterprise","question":question}).json()
    assert answer["agent"]["outcome"]=="clarify" and not answer["citations"]


def test_new_library_and_access_revocation(client):
    data={"username":"tenant-manager","password":"temporary-test-only"}
    uid=client.post("/api/auth/register",json=data).json()["id"]
    async def promote():
        await accounts.Account.filter(id=uid).update(role="admin")
    client.portal.call(promote)
    auth={"Authorization":"Bearer "+client.post("/api/auth/login",json=data).json()["access_token"]}
    root="/api/knowledge-bases/enterprise"
    docs=client.get(root+"/documents",headers=auth).json()
    assert docs["total"]==4 and sum(x["chunk_count"] for x in docs["items"])==125
    grant=root+"/members/"+uid
    assert client.put(grant,json={"permission":"read"},headers=auth).status_code==200
    q={"kb_id":"enterprise","question":"ERR-5021 怎么处理？整机质保多久？"}
    a=client.post("/api/chat",headers=auth,json=q).json()
    assert len(a["citations"])==2 and {c["title"].split(".")[-1] for c in a["citations"]}=={"pdf","xlsx"}
    assert client.delete(grant,headers=auth).status_code==204
    assert client.get(f"/api/citations/{a['request_id']}/1",headers=auth).status_code==404
    assert client.post("/api/chat",headers=auth,json=q).status_code==403


@pytest.mark.parametrize("global_mode", [False, True])
def test_enterprise_generation_policy(client, monkeypatch, global_mode):
    from backend.app import deepseek
    monkeypatch.setattr(config, "GENERATION","deepseek")
    monkeypatch.setattr(config, "BGE_COURSE", global_mode)
    monkeypatch.setattr(config, "DEEPSEEK_KBS", {"*"})
    monkeypatch.setattr(config, "API_KEY", "mock")
    seen=[]
    async def draft(q,docs,budget):
        assert len(docs)==1 and "ERR-3011" in docs[0].text
        seen.append("draft")
        return [deepseek.Claim(source=1,quote="RS485 通信超时",answer="RS485 通信超时")]
    async def audit(q,claims,docs,budget):
        seen.append("audit")
        return True
    monkeypatch.setattr(deepseek,"draft",draft)
    monkeypatch.setattr(deepseek,"audit",audit)
    reply=client.post("/api/chat",json={"kb_id":"enterprise","question":"ERR-3011 是什么？"}).json()
    assert reply["status"]=="answered" and "RS485 通信超时" in reply["answer"]
    if global_mode:
        assert seen == ["draft", "audit"] and reply["agent"]["mode"] == "deepseek"
    else:
        assert seen == [] and reply["agent"]["mode"] == "extract"
    assert reply["agent"]["calls"] == 0


def test_rebuild_and_masking():
    from backend.app.ai.local import enterprise
    chunks=enterprise()
    assert all(c.kb_id=="enterprise" and c.tenant_id=="demo" for c in chunks)
    assert sum("[已隐藏]" in c.text for c in chunks)==1
    assert any("不属于免费保修" in c.text and "火灾" in c.text and "至第2页" in c.location for c in chunks)


def test_course_table_scope(monkeypatch):
    import asyncio
    from backend.app import agent as graph
    from backend.app.schemas import Identity
    from backend.app.services import library

    monkeypatch.setattr(config, "MODE", "course")
    actor = Identity(tenant_id="demo", user_id="7", kb_ids=["207"])
    rows, _ = parse_document("test.xlsx", book(), tenant_id="demo", kb_id="207")

    async def scoped(tenant, kb):
        assert (tenant, kb) == ("demo", "207")
        return rows

    monkeypatch.setattr(library, "rows", scoped)
    work = graph.Work(request=dict(kb_id="207", actor=actor, request_id="course-xlsx"),
                      online=False, tasks=["ERR-0099 影响采集吗？"], pending=[0])

    async def run():
        await graph.retrieve(work)
        await graph.rerank(work)

    asyncio.run(run())
    assert work.exact == {0}
    assert work.evidence == [rows[0]]


def test_dual_deepseek_requires_explicit_public_library(monkeypatch):
    monkeypatch.setattr(config, "BGE_COURSE", True)
    monkeypatch.setattr(config, "ENTERPRISE_ID", "209")
    monkeypatch.setattr(config, "GENERATION", "deepseek")
    monkeypatch.setattr(config, "DEEPSEEK_KBS", {"209", "210"})
    monkeypatch.setattr(config, "API_KEY", "mock")
    assert not config.online_for("209")
    assert not config.online_for("207")
    assert config.online_for("210")
    monkeypatch.setattr(config, "API_KEY", "")
    assert not config.online_for("210")


def test_all_dual_libraries_use_deepseek(monkeypatch):
    monkeypatch.setattr(config, "BGE_COURSE", True)
    monkeypatch.setattr(config, "DEEPSEEK_KBS", {"*"})
    monkeypatch.setattr(config, "ENTERPRISE_ID", "209")
    monkeypatch.setattr(config, "API_KEY", "mock")
    monkeypatch.setattr(config, "GENERATION", "deepseek")
    assert all(config.online_for(k) for k in ("206", "207", "208", "209", "917"))
    assert not config.online_for(None)
    monkeypatch.setattr(config, "API_KEY", "")
    assert not config.online_for("209")
    monkeypatch.setattr(config, "API_KEY", "mock")
    monkeypatch.setattr(config, "GENERATION", "extract")
    assert not config.online_for("206")

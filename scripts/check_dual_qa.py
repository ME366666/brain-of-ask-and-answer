"""Run only on the disposable two-database fixture, never on the working catalog."""
import os, secrets
from dotenv import dotenv_values
from fastapi.testclient import TestClient
if not __debug__:
    raise SystemExit("Tests require assertions")
env=dotenv_values("data/qa-isolated/.env.course")
from urllib.parse import urlsplit
if any((u.hostname, u.port) != ("127.0.0.1", port) for u,port in (
    (urlsplit(env.get("DB_URL", "")), 13307), (urlsplit(env.get("VECTOR_DSN", "")), 15433))):
    raise SystemExit("Only use the local isolated test volumes")
os.environ.update(env,QA_PROFILE='course',QA_DUAL_BGE='1',QA_DEEPSEEK_KBS='',COURSE_ONLINE='0', LANGCHAIN_TRACING_V2='false',LANGSMITH_TRACING='false')
from backend.app.main import app
from backend.app import config,accounts
from backend.app.services import course_search
import asyncpg
def main():
    with TestClient(app) as c:
        kb=config.ENTERPRISE_ID
        print(c.get('/api/health').json(),flush=True)
        def login():
            creds=dict(username="qa"+secrets.token_hex(5),password=secrets.token_hex(18))
            uid=c.post('/api/auth/register',json=creds).json()['data']['id']
            token=c.post('/api/auth/login',json=creds).json()['data']['access_token']
            return uid,{'token':token}
        uid,h=login()
        q={'kb_id':kb,'question':'ERR-3011 如何处理？'}
        assert c.post('/api/chat',headers=h,json=q).json()['code']=='403'
        async def grant(uid):
            await accounts.Membership.create(account_id=uid,tenant="demo",kb_id=kb,permission="read")
        c.portal.call(grant,uid)
        def ask(q,sid=None,headers=h):
            r=c.post('/api/chat',headers=headers,json=dict(kb_id=kb,question=q,session_id=sid)).json()
            assert r['code']=='200',str(r)[:150]
            return r['data']
        result=ask(q['question'])
        print(result['status'],result['answer'][:90],flush=True)
        assert result['status']=='answered' and result["agent"]["calls"]==0
        assert "ERR-3011" in ask("那它影响采集吗？",result["session_id"])["answer"]
        docs=c.portal.call(course_search.chunks,"demo",kb)
        assert len(docs)==125 and len(set(d.doc_id for d in docs))==4
        async def dbcheck():
            pg=await asyncpg.connect(config.VECTOR_DSN)
            try:
                vec=await pg.fetch("select doc_id,chunk_id,vector_dims(embedding) as dim from qa_bge_chunks where kb_id=$1",kb)
                assert len(vec)==125 and {(x["doc_id"],x["chunk_id"],x["dim"]) for x in vec}=={(x.doc_id,x.chunk_id,512) for x in docs}
            finally:await pg.close()
        c.portal.call(dbcheck)
        print("DB, ACL & follow-up OK", flush=True)
        from scripts.check_enterprise import CASES
        tests=[(q,terms,None) for q,*terms in CASES]
        for doc in docs:
            if not doc.title.endswith(".xlsx"):continue
            fields=dict(x.split("：",1) for x in doc.text.split(" | "))
            key=fields.get("故障代码")
            question=(key+" 的触发条件是什么，如何处理？" if key else
                      fields["指示灯"]+"灯"+fields["状态"]+"是什么意思？")
            tests.append((question,[doc.text],doc.location))
        assert len(tests)==90
        _,other=login()
        errors=[]
        for index,(q,terms,loc) in enumerate(tests,1):
            a=ask(q)
            refs=a["citations"]
            valid=(a["status"]==("answered" if terms else "refused") and bool(refs)==bool(terms)
                   and all(s in a["answer"] for s in terms) and a["agent"]["outcome"]!="partial"
                   and not a["agent"]["calls"] and (not loc or [r["location"] for r in refs]==[loc]))
            for j,ref in enumerate(refs,1):
                path=f"/api/citations/{a['request_id']}/{j}"
                citation=c.get(path,headers=h).json()
                assert citation["code"]=="200" and citation["data"]["text"]==ref["text"]
                assert c.get(path,headers=other).json()["code"] in {"403","404"}
                assert ref["kb_id"]==kb and ref["text"] in a["answer"]
            if not valid:
                errors.append(index)
                print("Failed",index,q,a["status"],a["answer"][:50],flush=True)
            if index%10==0:print("checked",index,flush=True)
        print("dual",len(tests)-len(errors),"/",len(tests))
        assert not errors,errors

if __name__=="__main__":
    main()

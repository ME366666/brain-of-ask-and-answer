"""Exercise course persistence against a disposable MySQL clone on port 13307."""
import os
import secrets
from urllib.parse import urlsplit
from uuid import uuid4

import asyncpg
from dotenv import dotenv_values
from fastapi.testclient import TestClient


def main():
    env = dotenv_values(".env.course")
    url = urlsplit(env["DB_URL"])
    if url.hostname != "127.0.0.1" or url.port != 13306:
        raise SystemExit("Expected local course compose settings")
    os.environ.update(QA_PROFILE="course", DB_URL=env["DB_URL"].replace(":13306/", ":13307/"),
                      COURSE_ONLINE="0", DASHSCOPE_API_KEY="", GENERATION_MODE="extract")
    from backend.app.main import app
    from backend.app import config
    from backend.app.services import course, course_search
    from backend.app.accounts import Membership
    account = dict(username="smoke-" + uuid4().hex, password=secrets.token_urlsafe(32))
    kb = "207"
    with TestClient(app) as c:
        created = c.post("/api/auth/register", json=account)
        assert created.json()["code"] == "200", created.text
        uid = created.json()["data"]["id"]
        assert c.post("/api/auth/register", json=account).json()["code"] == "409"
        login = c.post("/api/auth/login", json=account).json()["data"]
        assert login["expires_in"] == 86400 and login["user"]["role"] == "USER"
        c.headers["token"] = login["access_token"]
        ask = {"kb_id": kb, "question": "年假提前几天申请？"}
        assert c.post("/api/chat", json=ask).json()["code"] == "403"

        async def grant():
            await Membership.create(account_id=uid, tenant="demo", kb_id=kb, permission="read")
            docs = await course_search.chunks("demo", kb)
            pg = await asyncpg.connect(config.VECTOR_DSN)
            try:
                table = "demo_chunk_vector" if config.DEMO_VECTORS else "knowledge_chunk_vector"
                seed = await pg.fetchval(f"SELECT embedding::text FROM {table} WHERE kb_id=207 LIMIT 1")
            finally:
                await pg.close()
            hits = await course_search.nearest(kb, seed, 5, docs, demo=config.DEMO_VECTORS)
            assert len(hits) == 5 and hits[0].score > .999

        c.portal.call(grant)
        reply = c.post("/api/chat", json=ask)
        assert reply.status_code == 200, reply.text[:200]
        assert reply.json()["code"] == "200", reply.text[:140]
        result = reply.json()["data"]
        print(result["status"], result["trace"])
        assert result["status"] == "answered" and result["citations"]
        rid = result["request_id"]
        for rating in ("up", "down"):
            assert c.put(f"/api/requests/{rid}/feedback", json={"rating": rating}).json()["code"] == "200"
        assert c.get(f"/api/citations/{rid}/1?context=true").json()["code"] == "200"
        audit = c.portal.call(course.rows,
            "SELECT s.message_count,r.total_step,(SELECT count(*) FROM agent_step WHERE run_id=r.id) steps,"
            "(SELECT count(*) FROM message_reference WHERE message_id=m.id) refs,"
            "(SELECT count(*) FROM message_feedback WHERE message_id=m.id) votes "
            "FROM agent_run r JOIN chat_session s ON s.id=r.session_id JOIN chat_message m ON r.message_id=m.id "
            "WHERE r.run_no=%s AND s.user_id=%s", rid, uid)
        print(audit)
        assert audit[0]["message_count"] == 2 and audit[0]["votes"] == 1
        assert audit[0]["steps"] == audit[0]["total_step"] == len(result["trace"])
        assert audit[0]["refs"] == len(result["citations"])
        assert "event: done" in c.post("/api/chat/stream", json=ask).text
        async def promote():
            from backend.app.accounts import Account
            await course.role(uid, "admin")
            await Account.filter(id=uid).update(role="admin")

        c.portal.call(promote)
        assert c.get("/api/users").json()["data"]["list"]
        kb_response = c.post("/api/knowledge-bases", json={"name": "独立验收库"}).json()
        assert kb_response["code"] == "200", kb_response
        base_url = "/api/knowledge-bases/" + kb_response["data"]["id"]
        upload = c.post(base_url + "/documents", files={"file": ("note.txt", "每年组织四次安全培训。".encode())})
        assert upload.json()["code"] == "200", upload.text
        doc = upload.json()["data"]["id"]
        assert c.get(base_url + "/documents").json()["data"]["total"] == 1
        assert c.delete(base_url + "/documents/" + doc).json()["code"] == "200"
        assert c.delete(base_url).json()["code"] == "200"
        assert c.post("/api/auth/logout").json()["code"] == "200"
        assert c.get("/api/sessions").json()["code"] == "401"


if __name__ == "__main__":
    main()

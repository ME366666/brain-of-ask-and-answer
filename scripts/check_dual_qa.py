"""Run only on the disposable two-database fixture, never on the working catalog."""
import os
import secrets
from urllib.parse import urlsplit

import asyncpg
from dotenv import dotenv_values
from fastapi.testclient import TestClient

if not __debug__:
    raise SystemExit("Tests require assertions")
env = dotenv_values("data/qa-isolated/.env.course")
if any((u.hostname, u.port) != ("127.0.0.1", port) for u, port in (
    (urlsplit(env.get("DB_URL", "")), 13307), (urlsplit(env.get("VECTOR_DSN", "")), 15433)
)):
    raise SystemExit("Only use the local isolated test volumes")
os.environ.update(env, TASK1_KB_MAP="{}", QA_PROFILE="course", QA_DUAL_BGE="1",
                  QA_COURSE_GENERATION="extract", COURSE_ONLINE="0", LANGCHAIN_TRACING_V2="false",
                  LANGSMITH_TRACING="false")

from backend.app.main import app
from backend.app import config
from backend.app.services import course_search

assert config.DB_URL == env["DB_URL"] and config.VECTOR_DSN == env["VECTOR_DSN"]


def main():
    with TestClient(app) as c:
        def login():
            creds = dict(username="qa" + secrets.token_hex(5), password=secrets.token_hex(18))
            assert c.post("/api/auth/register", json=creds).json()["code"] == "200"
            token = c.post("/api/auth/login", json=creds).json()["data"]["access_token"]
            return {"token": token}

        h, other = login(), login()
        ids = c.get("/api/auth/me", headers=h).json()["data"]["kb_ids"]
        assert set(ids) == {"206", "207", "208"}

        async def verify():
            pg = await asyncpg.connect(config.VECTOR_DSN)
            try:
                for kb, count, files in (("206", 26, 4), ("207", 42, 4), ("208", 42, 3)):
                    docs = await course_search.chunks("demo", kb)
                    assert len(docs) == count and len({d.doc_id for d in docs}) == files
                    rows = await pg.fetch(
                        "SELECT document_id,chunk_id,content,vector_dims(embedding) AS dim "
                        "FROM knowledge_chunk_vector WHERE kb_id=$1", int(kb))
                    assert {(str(r["document_id"]), str(r["chunk_id"]), r["content"].strip(), r["dim"])
                            for r in rows} == {(d.doc_id, d.chunk_id, d.text, 1024) for d in docs}
            finally:
                await pg.close()

        c.portal.call(verify)
        for kb, question, expected in [
            ("206", "ERR-3011 如何处理？", "ERR-3011"),
            ("207", "年休假需要提前几天申请？", "5 个工作日"),
            ("207", "病假须提供哪些材料？", "挂号记录"),
            ("208", "整机质保多长时间？", "24 个月"),
        ]:
            response = c.post("/api/chat", headers=h, json=dict(kb_id=kb, question=question)).json()
            assert response["code"] == "200", response.get("msg")
            answer = response["data"]
            print(kb, question, answer["status"], answer["answer"][:100], flush=True)
            assert answer["status"] == "answered" and expected in answer["answer"]
            assert answer["citations"] and not answer["agent"]["calls"]
            for i, ref in enumerate(answer["citations"], 1):
                path = f"/api/citations/{answer['request_id']}/{i}"
                assert ref["kb_id"] == kb and c.get(path, headers=h).json()["data"]["text"] == ref["text"]
                assert c.get(path, headers=other).json()["code"] in {"403", "404"}
        print("Course documents, vectors, answers and private citations OK")


if __name__ == "__main__":
    main()

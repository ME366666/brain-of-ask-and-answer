"""独立双库联调探针。插入和查询只在事务内生效。"""
import asyncio
import os
import asyncpg
from pgvector.asyncpg import register_vector
from tortoise import Tortoise, connections
from backend.app import config
from backend.app.retrieval import encode

async def main():
    if not config.DB_URL.startswith("mysql://") or not os.getenv("VECTOR_DSN"):
        raise SystemExit("Set DB_URL (mysql) and VECTOR_DSN in .env first")
    await Tortoise.init(db_url=config.DB_URL, modules={"models":["backend.app.storage"]})
    try:
        print("MySQL", await connections.get("default").execute_query_dict("SELECT 1 AS ok"))
    finally:
        await Tortoise.close_connections()
    db = await asyncpg.connect(os.environ["VECTOR_DSN"])
    try:
        await register_vector(db)
        tx= db.transaction()
        await tx.start()
        try:
            v=encode("process")
            await db.execute("INSERT INTO qa_demo_chunks VALUES ($1,$2,$3,$4,$5)",
                             "probe", "hr", "sample", "c17", v)
            row=await db.fetchval("SELECT chunk_id FROM qa_demo_chunks WHERE tenant_id=$1 AND kb_id=$2 ORDER BY embedding <=> $3 LIMIT 1", "probe", "hr", v)
            assert row=="c17"
            print("pgvector OK")
        finally:
            await tx.rollback()
    finally:
        await db.close()

if __name__ == "__main__":
    asyncio.run(main())

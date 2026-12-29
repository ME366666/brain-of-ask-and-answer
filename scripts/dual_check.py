"""Initialize the local dual database and verify MySQL/pgvector identity before login."""
import asyncio
import os

os.environ.update(QA_PROFILE="course", QA_DUAL_BGE="1", COURSE_ONLINE="0")

import asyncpg
from tortoise import Tortoise
from backend.app import config
from backend.app.settings import TORTOISE_ORM
from backend.app.services import course, course_search, enterprise
from backend.app.ai import neural, vector_store


async def check():
    await Tortoise.init(**TORTOISE_ORM)
    try:
        await Tortoise.generate_schemas(safe=True)
        await enterprise.prepare()
        await course.sync_catalog()
        pg = await asyncpg.connect(config.VECTOR_DSN, timeout=8)
        try:
            for row in await course.catalog():
                kb = str(row["id"])
                if config.course_hub_id("demo", kb):
                    continue
                if kb != config.ENTERPRISE_ID:
                    await enterprise.refresh(kb)
                docs = await course_search.chunks("demo", kb)
                vec = await pg.fetch("SELECT doc_id,chunk_id,snapshot,vector_dims(embedding) AS dim "
                                     "FROM qa_bge_chunks WHERE tenant_id='demo' AND kb_id=$1 AND model_version=$2",
                                     kb, neural.VERSION)
                snapshot = vector_store.snapshot(docs)
                if ({(v["doc_id"], v["chunk_id"]) for v in vec} != {(d.doc_id, d.chunk_id) for d in docs}
                    or any(v["dim"] != neural.DIM or v["snapshot"] != snapshot for v in vec)):
                    raise RuntimeError(f"知识库 {kb} 的文档与向量不一致")
                print(f"{row['name']} · {len(docs)} 条，双库核对通过")
        finally:
            await pg.close()
    finally:
        await Tortoise.close_connections()


if __name__ == "__main__":
    asyncio.run(check())

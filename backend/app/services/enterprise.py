"""Prepare the local BGE index for course documents, without adding any documents."""
import asyncio

import asyncpg
import numpy as np

from .. import config
from ..ai import neural, vector_store
from . import course_search


async def prepare():
    from ..ai import hyde
    await asyncio.to_thread(neural.model, neural.ENCODER)
    await asyncio.to_thread(neural.model, neural.RERANKER)
    await asyncio.to_thread(hyde.load)
    pg = await asyncpg.connect(config.VECTOR_DSN, timeout=8)
    try:
        await pg.execute((config.ROOT / "infra/02_bge.sql").read_text(encoding="utf8"))
    finally:
        await pg.close()


async def refresh(kb):
    docs = await course_search.chunks("demo", kb)
    if docs:
        # This operation also repairs a previous interrupted PG write. Never replay deleted documents.
        probe = np.ones(neural.DIM, dtype=np.float32)
        await vector_store.pg_scores(("demo", kb, neural.VERSION), vector_store.snapshot(docs),
                                     docs, probe, 1)
    else:
        pg = await asyncpg.connect(config.VECTOR_DSN)
        try:
            await pg.execute("DELETE FROM qa_bge_chunks WHERE tenant_id='demo' AND kb_id=$1 "
                             "AND model_version=$2", kb, neural.VERSION)
        finally:
            await pg.close()
    print(f"资料索引 KB={kb} · MySQL {len(docs)} 个片段 · pgvector 512 维", flush=True)

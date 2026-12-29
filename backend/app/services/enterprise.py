"""Import the reviewed local corpus exactly once, then verify/rebuild its pgvector snapshot."""
import asyncio
from collections import defaultdict
from types import SimpleNamespace

import asyncpg
import numpy as np
from tortoise.transactions import in_transaction

from .. import accounts, config
from ..ai import local, neural, vector_store
from . import course, course_search


async def seed():
    await course.write("CREATE TABLE IF NOT EXISTS qa_seed_registry ("
                       "seed_name VARCHAR(64) PRIMARY KEY,kb_id INT NULL)")
    async with in_transaction():
        await course.write("INSERT INTO qa_seed_registry(seed_name) VALUES ('enterprise-v1') ON DUPLICATE KEY UPDATE seed_name=seed_name")
        entry, = await course.rows("SELECT kb_id FROM qa_seed_registry "
                                   "WHERE seed_name='enterprise-v1' FOR UPDATE")
        if entry["kb_id"] is not None:
            return str(entry["kb_id"])
        name = "企业实训资料"
        if await course.rows("SELECT id FROM knowledge_base WHERE name=%s AND status='正常'", name):
            raise RuntimeError("同名库已存在，未覆盖。请先核对并更名已有库。")
        docs = defaultdict(list)
        for c in local.enterprise():
            docs[c.title].append(c)
        if len(docs) != 4 or sum(map(len, docs.values())) != 125:
            raise RuntimeError("企业资料清单不完整")
        kb = await course.new_base(SimpleNamespace(id=None),
                                   {"name": name, "description": "设备、售后与差旅制度 · 限本地处理"})
        if config.course_hub_id("demo", kb):
            raise RuntimeError("企业实训资料不可映射外部知识中枢")
        for title, parts in docs.items():
            await course_search.add_document(kb, title, None, parts)
        await course.write("UPDATE qa_seed_registry SET kb_id=%s WHERE seed_name='enterprise-v1'", kb)
        for admin in await accounts.Account.filter(tenant="demo", role="admin"):
            await accounts.Membership.get_or_create(account_id=admin.id, tenant="demo", kb_id=kb,
                                                    defaults={"permission": "manage"})
        return kb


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
    config.ENTERPRISE_ID = kb = await seed()
    if config.course_hub_id("demo", kb):
        raise RuntimeError("企业实训资料不可映射外部知识中枢")
    await refresh(kb)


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

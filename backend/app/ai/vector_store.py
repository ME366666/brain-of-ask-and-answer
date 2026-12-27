"""本地模型持久层。SQL 只返回名次和编号，原文始终来自本次授权快照。"""
import asyncio
from contextlib import closing
import hashlib
import json
import sqlite3

import numpy as np

from .. import config
from . import neural
from .queries import scenario


def snapshot(docs):
    digest = hashlib.sha256()
    for c in docs:
        digest.update(json.dumps([c.doc_id, c.chunk_id, c.title, c.text],
                                 ensure_ascii=False).encode())
    return digest.hexdigest()


def matrix(docs):
    vectors = neural.passages(docs)
    norms = np.linalg.norm(vectors, axis=1, keepdims=True)
    if not np.all(norms > 0):
        raise ValueError("Invalid document vectors")
    return (vectors / norms).astype("<f4")


def sqlite_matrix(scope, version, docs):
    path = config.LOCAL_CORPUS.with_name("bge-vectors.sqlite3")
    with closing(sqlite3.connect(path, timeout=10)) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS embeddings (
            tenant TEXT, kb TEXT, model TEXT, snapshot TEXT, vectors BLOB,
            PRIMARY KEY (tenant, kb, model))""")
        row = db.execute("""SELECT vectors FROM embeddings
            WHERE tenant=? AND kb=? AND model=? AND snapshot=?""", (*scope, version)).fetchone()
        if row and len(row[0]) == len(docs) * neural.DIM * 4:
            vectors = np.frombuffer(row[0], dtype="<f4").reshape(len(docs), neural.DIM)
            if np.isfinite(vectors).all() and np.allclose(np.linalg.norm(vectors, axis=1), 1, atol=1e-4):
                return vectors
        vectors = matrix(docs)
        with db:
            db.execute("INSERT OR REPLACE INTO embeddings VALUES (?,?,?,?,?)",
                       (*scope, version, vectors.tobytes()))
        return vectors


async def pg_scores(scope, version, docs, query, limit):
    import asyncpg
    from pgvector.asyncpg import register_vector
    db = await asyncpg.connect(config.VECTOR_DSN, timeout=5, command_timeout=15)
    try:
        await register_vector(db)
        async with db.transaction():
            # 同一授权范围的替换与读取串行，其他库互不阻塞。
            await db.execute("SELECT pg_advisory_xact_lock(hashtextextended($1,0))", json.dumps(scope))
            count = await db.fetchval("""SELECT count(*) FROM qa_bge_chunks WHERE
                tenant_id=$1 AND kb_id=$2 AND model_version=$3 AND snapshot=$4""", *scope, version)
            if count != len(docs):
                vectors = await asyncio.to_thread(matrix, docs)
                await db.execute("""DELETE FROM qa_bge_chunks WHERE
                    tenant_id=$1 AND kb_id=$2 AND model_version=$3""", *scope)
                await db.executemany("""INSERT INTO qa_bge_chunks
                    (tenant_id,kb_id,model_version,snapshot,ordinal,doc_id,chunk_id,embedding)
                    VALUES ($1,$2,$3,$4,$5,$6,$7,$8)""",
                    [(*scope, version, i, c.doc_id, c.chunk_id, vectors[i]) for i, c in enumerate(docs)])
            rows = await db.fetch("""SELECT ordinal,doc_id,chunk_id,1-(embedding <=> $5) AS score
                FROM qa_bge_chunks WHERE tenant_id=$1 AND kb_id=$2 AND model_version=$3
                AND snapshot=$4 ORDER BY embedding <=> $5, ordinal LIMIT $6""",
                *scope, version, query, limit)
            scores = np.zeros(len(docs))
            for i, doc, chunk, score in rows:
                if not 0 <= i < len(docs) or (docs[i].doc_id, docs[i].chunk_id) != (doc, chunk):
                    raise ValueError("Vector snapshot mismatch")
                scores[i] = score
            return scores
    finally:
        try:
            await db.close(timeout=1)
        except TimeoutError:
            # 部分代理不响应 Terminate，此时事务已结束。
            db.terminate()


def scores(req, docs, *, hypothesis=None):
    scope = (req.tenant_id, req.kb_id, neural.VERSION)
    version = snapshot(docs)
    # 长问题保留开头的主体和末尾的追问。
    raw = req.query if len(req.query) <= 420 else req.query[:210] + " " + req.query[-210:]
    text = raw + " " + scenario(req.query)
    query = neural.encode(["为这个句子生成表示以用于检索相关文章：" + text.strip()])[0]
    if hypothesis is None and config.HYDE_MODE == "qwen":
        from .hyde import hypothesis as generate
        hypothesis = generate(req.query)
    if hypothesis:
        # 假设文段用文档编码，保留原问方向以限制生成偏移。
        direction = 0.7 * query + 0.3 * neural.encode([hypothesis])[0]
        query = direction / np.linalg.norm(direction)
    if config.VECTOR_STORE == "pgvector":
        return asyncio.run(pg_scores(scope, version, docs, query, req.top_k))
    return sqlite_matrix(scope, version, docs) @ query

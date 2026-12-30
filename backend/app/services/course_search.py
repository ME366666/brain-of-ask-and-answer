"""Course BM25 and text-embedding-v4 retrieval, joined on the three source IDs."""
import asyncio
import math

import asyncpg
import httpx

from .. import config
from ..ai import local
from ..settings import PGVECTOR
from ..schemas import Chunk, Hit, SearchOut
from .course import rows, insert, write


def course_id(value):
    return value.isascii() and value.isdecimal() and len(value) <= 20 and str(int(value)) == value


async def document_index(tenant, kb):
    """List metadata without loading all document bodies into memory."""
    if tenant != "demo" or not course_id(kb):
        return []
    return await rows(
        "SELECT d.id,d.name,COUNT(c.id) AS chunk_count FROM knowledge_document d "
        "JOIN knowledge_base b ON b.id=d.kb_id AND b.status='正常' "
        "LEFT JOIN knowledge_chunk c ON c.document_id=d.id AND c.kb_id=d.kb_id AND c.chunk_type<>'父块' "
        "WHERE d.kb_id=%s AND d.parse_status='解析完成' GROUP BY d.id,d.name", kb)


async def document_text(tenant, kb, key):
    if tenant != "demo" or not course_id(kb) or not course_id(key):
        return None
    # Both reads check the library and the document, including after a concurrent removal.
    scope = ("FROM knowledge_document d JOIN knowledge_base b ON b.id=d.kb_id AND b.status='正常' "
             "WHERE d.kb_id=%s AND d.id=%s AND d.parse_status='解析完成'")
    doc = await rows("SELECT d.name,d.parsed_text " + scope, kb, key)
    if not doc:
        return None
    text = doc[0]["parsed_text"]
    if text and text.strip():
        return doc[0]["name"], "parsed", text
    parts = await rows(
        "SELECT c.chunk_type,c.content FROM knowledge_chunk c "
        "WHERE c.kb_id=%s AND c.document_id=%s AND EXISTS (SELECT 1 " + scope + ") "
        "ORDER BY c.chunk_index,c.id", kb, key, kb, key)
    # Parent chunks overlap their children. Use them only for parent-only imports.
    body = [row for row in parts if row["chunk_type"] != "父块"] or parts
    if body:
        return doc[0]["name"], "chunks", "\n\n".join(row["content"] for row in body)
    return None


async def chunks(tenant, kb):
    if tenant != "demo" or not course_id(kb):
        return []
    docs = await rows(
        "SELECT c.id,c.document_id,c.chunk_index,c.title_path,c.content,d.name "
        "FROM knowledge_chunk c JOIN knowledge_document d ON c.document_id=d.id AND c.kb_id=d.kb_id "
        "JOIN knowledge_base b ON b.id=c.kb_id WHERE b.status='正常' AND b.id=%s "
        "AND d.parse_status='解析完成' AND c.chunk_type<>'父块' ORDER BY c.document_id,c.chunk_index,c.id", kb)
    return [Chunk(tenant_id=tenant, kb_id=kb, doc_id=str(d["document_id"]), chunk_id=str(d["id"]),
                  title=d["name"], location=(d["title_path"] or f"片段 {d['chunk_index']}")[:256],
                  text=d["content"]) for d in docs]


async def embed(text):
    async with httpx.AsyncClient(timeout=20, trust_env=False) as client:
        response = await client.post(config.DASH_URL + "/compatible-mode/v1/embeddings",
                                     headers={"Authorization": "Bearer " + config.EMBED_KEY},
                                     json={"model": PGVECTOR["model"], "input": [text],
                                           "dimensions": PGVECTOR["dimension"]})
        response.raise_for_status()
        vector = response.json()["data"][0]["embedding"]
    if (not isinstance(vector, list) or len(vector) != PGVECTOR["dimension"]
            or not all(type(v) in (int, float) and math.isfinite(v) for v in vector) or not any(vector)):
        raise ValueError("Invalid course embedding")
    return str(vector)


def keyword(req, docs):
    index = local.build_index(req.tenant_id, req.kb_id, tuple((c.title, c.text) for c in docs), "baseline")
    if not index:
        return []
    scores = index[0].get_scores(list(dict.fromkeys(local.lexical(req.query))))
    order = sorted(range(len(docs)), key=lambda i: -scores[i])
    return [Hit(**docs[i].model_dump(), rank=rank, score=float(scores[i]))
            for rank, i in enumerate(order[:req.top_k], 1) if scores[i] > 0]


async def nearest(kb, vector, limit, docs, *, demo=False):
    table = "demo_chunk_vector" if demo else "knowledge_chunk_vector"
    by_id = {(int(d.chunk_id), int(d.doc_id)): d for d in docs if d.kb_id == kb}
    db = await asyncpg.connect(config.VECTOR_DSN, timeout=5, command_timeout=15)
    try:
        hits = await db.fetch(
            "SELECT chunk_id,document_id,content,1-(embedding <=> $1::text::vector) AS score "
            f"FROM {table} WHERE kb_id=$2 AND embedding IS NOT NULL "
            "AND chunk_id=ANY($3::integer[]) ORDER BY score DESC,chunk_id LIMIT $4",
            vector, int(kb), [c for c, _ in by_id], limit)
    finally:
        await db.close()
    result = []
    for h in hits:
        item = by_id.get((h["chunk_id"], h["document_id"]))
        if item and item.text == h["content"].strip():
            result.append(Hit(**item.model_dump(), rank=len(result)+1, score=h["score"]))
    return result


async def search(req, *, hypothesis=None):
    docs = await chunks(req.tenant_id, req.kb_id)
    if config.BGE_COURSE:
        # Reuse the same scoped BM25, HyDE and pgvector snapshot as the local pipeline.
        return await asyncio.to_thread(local.search, req, docs, hypothesis=hypothesis)
    bm25 = await asyncio.to_thread(keyword, req, docs) if docs else []
    vector = []
    if docs and config.EMBED_KEY:
        try:
            vector = await nearest(req.kb_id, await embed(req.query), req.top_k, docs)
        except (asyncpg.PostgresError, httpx.HTTPError, OSError, ValueError, KeyError, IndexError, TypeError) as error:
            raise ValueError("Course embedding retrieval unavailable") from error
    elif docs and config.DEMO_VECTORS:
        from ..ai.demo_vectors import features
        query = features(req.query)
        if any(query):
            hits = await nearest(req.kb_id, str(query), req.top_k, docs, demo=True)
            vector = [h for h in hits if h.score > 0]
    return SearchOut(request_id=req.request_id, bm25=bm25, vector=vector)


async def add_document(kb, name, actor_id, parts):
    key = await insert("INSERT INTO knowledge_document "
                       "(kb_id,name,file_name,parse_status,chunk_count,upload_user_id) "
                       "VALUES (%s,%s,%s,'解析完成',%s,%s)", kb, name[:255], name, len(parts), actor_id)
    for i, c in enumerate(parts, 1):
        await insert("INSERT INTO knowledge_chunk (kb_id,document_id,chunk_index,content,char_count,title_path) "
                     "VALUES (%s,%s,%s,%s,%s,%s)", kb, key, i, c.text, len(c.text), c.location)
    await write("UPDATE knowledge_base SET document_count=document_count+1,chunk_count=chunk_count+%s "
                "WHERE id=%s", len(parts), kb)
    return str(key)

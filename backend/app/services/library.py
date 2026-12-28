"""Local documents, scoped removal markers and citation checks."""
import asyncio
from uuid import uuid4

from fastapi import HTTPException
from tortoise.transactions import in_transaction

from ..ai import local
from ..models.document import Document
from ..schemas import Chunk
from .documents import DocumentError, MAX_BYTES, parse_document
from .knowledge_bases import ensure_grantable


def scope(tenant, kb):
    return Document.filter(tenant=tenant, kb_id=kb)


async def removed(tenant, kb):
    return set(await scope(tenant, kb).filter(removed=True).values_list("doc_id", flat=True))


async def rows(tenant, kb):
    source = await asyncio.to_thread(local.corpus)
    hidden = await removed(tenant, kb)
    result = [c for c in source if c.tenant_id == tenant and c.kb_id == kb and c.doc_id not in hidden]
    for parts in await scope(tenant, kb).filter(removed=False).values_list("chunks", flat=True):
        result.extend(Chunk.model_validate(c) for c in parts)
    return result


async def inventory(tenant, kb):
    result = {}
    for c in await rows(tenant, kb):
        item = result.setdefault(c.doc_id, dict(id=c.doc_id, name=c.title, status="ready",
                                               chunk_count=0, error_code=None))
        item["chunk_count"] += 1
    return sorted(result.values(), key=lambda item: item["id"])


async def upload(tenant, kb, file):
    data = await file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "文件超过 20 MiB")
    key = uuid4().hex
    try:
        chunks, _ = await asyncio.to_thread(parse_document, file.filename or "", data,
                                            tenant_id=tenant, kb_id=kb, doc_id=key)
    except DocumentError as exc:
        raise HTTPException(415 if str(exc) == "unsupported_type" else 422, str(exc)) from None
    async with in_transaction():
        await ensure_grantable(tenant, kb)
        await Document.create(tenant=tenant, kb_id=kb, doc_id=key, name=chunks[0].title,
                              chunks=[c.model_dump() for c in chunks])
    return dict(id=key, name=chunks[0].title, status="ready")


async def discard(tenant, kb, key):
    if not any(c.doc_id == key for c in await rows(tenant, kb)):
        raise HTTPException(404, "文档不存在")
    await Document.update_or_create(tenant=tenant, kb_id=kb, doc_id=key,
                                    defaults={"removed": True, "chunks": [], "name": ""})


def redacted(result, hidden):
    if any(c["doc_id"] in hidden for c in result["citations"]):
        return {**result, "status": "refused", "answer": "引用资料已移除，原回答不可见。", "citations": []}
    return result


async def search(req):
    from ..retrieval import validate_hits
    docs = await rows(req.tenant_id, req.kb_id)
    return validate_hits(req, await asyncio.to_thread(local.search, req, docs))

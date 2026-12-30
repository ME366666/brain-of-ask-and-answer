"""Local documents, scoped removal markers and citation checks."""
import asyncio
import logging
from pathlib import Path
from uuid import uuid4

from fastapi import HTTPException
from tortoise.transactions import in_transaction

from .. import config
from . import course, course_search
from ..ai import local
from ..accounts import Account
from ..models.document import Document, DocumentJob
from ..schemas import Chunk, SearchIn
from .documents import DocumentError, FORMATS, clean, MAX_BYTES, mask_passwords, parse_document
from .knowledge_bases import ensure_active


def scope(tenant, kb):
    return Document.filter(tenant=tenant, kb_id=kb)


async def removed(tenant, kb):
    return set(await scope(tenant, kb).filter(removed=True).values_list("doc_id", flat=True))


async def rows(tenant, kb):
    if config.COURSE:
        return await course_search.chunks(tenant, kb)
    source = await asyncio.to_thread(local.corpus)
    hidden = await removed(tenant, kb)
    result = [c for c in source if c.tenant_id == tenant and c.kb_id == kb and c.doc_id not in hidden]
    for parts in await scope(tenant, kb).filter(removed=False).values_list("chunks", flat=True):
        result.extend(Chunk.model_validate(c) for c in parts)
    return result


def job_info(job):
    return dict(id=job.doc_id, name=job.name, status=job.status, error_code=job.error_code,
                chunk_count=0)


async def inventory(tenant, kb):
    pending = await DocumentJob.filter(tenant=tenant, kb_id=kb).order_by("-created")
    result = {}
    if config.COURSE:
        for doc in await course_search.document_index(tenant, kb):
            key = str(doc["id"])
            result[key] = dict(id=key, name=doc["name"], status="ready",
                               chunk_count=doc["chunk_count"], error_code=None)
    else:
        for c in await rows(tenant, kb):
            item = result.setdefault(c.doc_id, dict(id=c.doc_id, name=c.title, status="ready",
                                                   chunk_count=0, error_code=None))
            item["chunk_count"] += 1
    recent = await scope(tenant, kb).filter(removed=False).order_by("-created").values_list("doc_id", flat=True)
    uploaded = [result.pop(key) for key in recent if key in result]
    return ([job_info(j) for j in pending if j.doc_id not in result]
            + uploaded + sorted(result.values(), key=lambda item: item["id"]))


async def document_content(tenant, kb, key):
    if config.COURSE:
        content = await course_search.document_text(tenant, kb, key)
    else:
        parts = [c for c in await rows(tenant, kb) if c.doc_id == key]
        content = (parts[0].title, "chunks", "\n\n".join(c.text for c in parts)) if parts else None
    if not content:
        raise HTTPException(404, "文档已移除或暂无可阅读的正文")
    title, source, text = content
    return dict(id=key, name=title, source=source, text=mask_passwords(text))


async def upload(actor, kb, file, tasks=None):
    name = Path((file.filename or "").replace("\\", "/")).name
    if Path(name).suffix.lower() not in FORMATS:
        raise HTTPException(415, "仅支持 PDF、DOCX、XLSX、Markdown 和 TXT")
    if len(name) > 256 or clean(name) != name:
        raise HTTPException(422, "文件名无效")
    data = await file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "文件超过 20 MiB")
    if not data:
        raise HTTPException(422, "文件为空")
    async with in_transaction():
        await ensure_active(actor.tenant, kb)
        job = await DocumentJob.create(tenant=actor.tenant, kb_id=kb, name=name, doc_id=uuid4().hex)
    if tasks is not None:
        tasks.add_task(process, job, data, actor.id)
        return job_info(job)
    return await process(job, data, actor.id, synchronous=True)


def index_chunks(tenant, kb, docs, chunks):
    # 用真实检索路径预热整个库。BGE 模式还会构建向量索引。
    probe = next((c for c in chunks if local.lexical(c.text[:1000])), None)
    if not probe:
        raise DocumentError("no_text")
    req = SearchIn(user_id="index-probe", tenant_id=tenant, kb_id=kb, request_id=uuid4().hex,
                   query=probe.text[:1000], top_k=1)
    hits = local.search(req, docs + chunks)
    if not hits.bm25 and not hits.vector:
        raise DocumentError("index_failed")


async def process(job, data, actor_id, synchronous=False):
    tenant, kb, key = job.tenant, job.kb_id, job.doc_id
    lookup = DocumentJob.filter(doc_id=key, tenant=tenant, kb_id=kb)
    error = "parse_failed"
    try:
        chunks, _ = await asyncio.to_thread(parse_document, job.name, data,
                                            tenant_id=tenant, kb_id=kb, doc_id=key)
        if not await lookup.filter(status="parsing").update(status="indexing"):
            raise DocumentError("interrupted")
        error = "index_failed"
        if not config.BGE_COURSE:
            await asyncio.to_thread(index_chunks, tenant, kb, await rows(tenant, kb), chunks)
        async with in_transaction():
            await ensure_active(tenant, kb)
            actor = await Account.filter(id=actor_id, tenant=tenant, active=True).first()
            if not actor or actor.role != "admin":
                raise DocumentError("access_revoked")
            if not await lookup.filter(status="indexing").delete():
                raise DocumentError("interrupted")
            if config.COURSE:
                key = await course_search.add_document(kb, job.name, actor_id, chunks)
                if config.BGE_COURSE:
                    from .enterprise import refresh
                    await refresh(kb)
            await Document.create(tenant=tenant, kb_id=kb, doc_id=key, name=job.name,
                                  chunks=[c.model_dump() for c in chunks])
        return dict(id=key, name=job.name, status="ready", chunk_count=len(chunks), error_code=None)
    except DocumentError as exc:
        error = str(exc)
    except HTTPException:
        error = "library_unavailable"
    except Exception:
        logging.getLogger(__name__).warning("Document processing failed: %s (%s)", key, error)
    if synchronous:
        await lookup.delete()
        raise HTTPException(422, error)
    await lookup.update(status="failed", error_code=error)


async def discard(tenant, kb, key):
    if await DocumentJob.filter(tenant=tenant, kb_id=kb, doc_id=key, status="failed").delete():
        return
    if not any(c.doc_id == key for c in await rows(tenant, kb)):
        raise HTTPException(404, "文档不存在")
    async with in_transaction():
        if config.COURSE:
            await course.write("UPDATE knowledge_base SET document_count=GREATEST(0,document_count-1),"
                               "chunk_count=GREATEST(0,chunk_count-(SELECT COUNT(*) FROM knowledge_chunk "
                               "WHERE document_id=%s AND kb_id=%s)) WHERE id=%s", key, kb, kb)
            await course.write("UPDATE knowledge_document SET parse_status='已移除' WHERE id=%s AND kb_id=%s",
                               key, kb)
            if config.BGE_COURSE:
                from .enterprise import refresh
                await refresh(kb)
        await Document.update_or_create(tenant=tenant, kb_id=kb, doc_id=key,
                                        defaults={"removed": True, "chunks": [], "name": ""})


def redacted(result, hidden):
    if any(c["doc_id"] in hidden for c in result["citations"]):
        return {**result, "agent": None, "status": "refused", "answer": "引用资料已移除，原回答不可见。", "citations": []}
    return result


async def search(req):
    from ..retrieval import validate_hits
    docs = await rows(req.tenant_id, req.kb_id)
    return validate_hits(req, await asyncio.to_thread(local.search, req, docs))

"""三种来源共用同一份检索契约和范围检查。"""
import asyncio
import httpx
import logging
from collections import defaultdict

from .services.knowledge_hub import search as remote_search

from . import config
from .ai import local, mock_search
from .ai.mock_search import CORPUS, encode  # 保留已有脚本的导入路径
from .schemas import Chunk, SearchIn, SearchOut


def local_search(req: SearchIn) -> SearchOut:
    try:
        return local.search(req, local.corpus())
    except (TimeoutError, OSError, ValueError):
        raise
    except Exception as exc:
        if config.RETRIEVAL_ENGINE != "bge":
            raise
        logging.getLogger("uvicorn.error").error("retrieval failed: %s", type(exc).__name__)
        raise ValueError("Local semantic search unavailable") from exc


def validate_hits(req: SearchIn, data: SearchOut) -> SearchOut:
    if data.request_id != req.request_id:
        raise ValueError("request mismatch")
    known = {}
    for channel in (data.bm25, data.vector):
        if len(channel) > req.top_k or {h.rank for h in channel} != set(range(1, len(channel) + 1)):
            raise ValueError("invalid ranking")
        seen = set()
        for h in channel:
            if (h.tenant_id, h.kb_id) != (req.tenant_id, req.kb_id):
                raise ValueError("scope mismatch")
            key = h.doc_id, h.chunk_id
            content = h.title, h.location, h.text
            if key in seen or known.setdefault(key, content) != content:
                raise ValueError("ambiguous source")
            seen.add(key)
    return data


async def retrieve(req: SearchIn) -> SearchOut:
    if config.MODE == "http" or config.course_hub_id(req.tenant_id, req.kb_id):
        # Never substitute a local corpus when the selected upstream is down.
        data = await remote_search(req)
    elif config.COURSE:
        from .services.course_search import search
        data = await search(req)
    else:
        if req.query == "模拟超时":
            raise httpx.ReadTimeout("demo")
        search = local_search if config.MODE == "local" else mock_search.local_search
        data = await asyncio.to_thread(search, req)
    return validate_hits(req, data)


def rrf(hits: SearchOut) -> list[Chunk]:
    scores = defaultdict(float)
    chunks = {}
    for channel in (hits.bm25, hits.vector):
        seen = set()
        for h in sorted(channel, key=lambda item: item.rank):
            key = (h.kb_id, h.doc_id, h.chunk_id)
            if key not in seen:
                seen.add(key)
                scores[key] += 1 / (60 + h.rank)
                chunks[key] = Chunk(**h.model_dump(exclude={"score", "rank"}))
    return [chunks[k] for k in sorted(chunks, key=lambda k: -scores[k])]

def rerank(query: str, hits: SearchOut, *, online=None) -> list[Chunk]:
    candidates = rrf(hits)
    if config.MODE == "mock":
        topic = mock_search.intent(query)
        return [c for c in candidates if topic and mock_search.INDEX.get(c.chunk_id) == topic][:2]
    return local.rerank(query, candidates, hits=hits, online=online)


def fused(channels):
    """同一轮所有预定检索表达的双路排名统一参与 RRF，保留唯一的原文。"""
    scores, chunks = defaultdict(float), {}
    for hits in channels:
        for ranking in (hits.bm25, hits.vector):
            for h in ranking:
                key = (h.kb_id, h.doc_id, h.chunk_id)
                c = Chunk(**h.model_dump(exclude={"score", "rank"}))
                if chunks.setdefault(key, c) != c:
                    raise ValueError("inconsistent source")
                scores[key] += 1 / (60 + h.rank)
    return [chunks[k] for k in sorted(chunks, key=lambda k: -scores[k])]

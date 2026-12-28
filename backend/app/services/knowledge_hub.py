"""Knowledge Hub 0.2.0 HTTP boundary. Never forward end-user credentials."""
import asyncio
from uuid import UUID

import httpx
from pydantic import BaseModel, Field

from .. import config
from ..schemas import Hit, SearchOut


class Fragment(BaseModel):
    chunk_id: UUID
    document_id: UUID
    knowledge_base_id: UUID
    parent_id: UUID | None = None
    chunk_type: str
    title: str
    content: str
    chunk_index: int = Field(ge=0)
    page_numbers: list[int] = []
    page_number: int | None = None
    heading_path: list[str] = []


class Child(Fragment):
    rank: int = Field(ge=1)
    score: float = Field(allow_inf_nan=False)


class Response(BaseModel):
    query: str
    knowledge_base_id: UUID
    vector_results: list[Child]
    bm25_results: list[Child]


def mapped(tenant, kb):
    value = config.TASK1_BASES.get(tenant, {}).get(kb)
    if not value:
        raise ValueError("No authorized upstream mapping")
    return str(UUID(value))


def client():
    return httpx.AsyncClient(base_url=config.TASK1_URL.rstrip("/") + "/", timeout=12, trust_env=False)


async def catalog(http):
    response = await http.get("knowledge/bases")
    response.raise_for_status()
    return {str(UUID(row["id"])): row["name"] for row in response.json()}


async def parent(http, child):
    if not child.parent_id:
        return None
    response = await http.get(f"knowledge/chunks/{child.parent_id}")
    response.raise_for_status()
    row = response.json()
    if (row.get("chunk_type") != "parent" or row.get("chunk_id") != str(child.parent_id)
            or row.get("knowledge_base_id") != str(child.knowledge_base_id)
            or row.get("document_id") != str(child.document_id)):
        raise ValueError("Parent scope mismatch")
    return row["content"]


async def source_detail(source):
    """Resolve a saved child only within its original document and authorized mapping."""
    expected = mapped(source["tenant_id"], source["kb_id"])
    async with asyncio.timeout(20), client() as http:
        r = await http.get(f"knowledge/chunks/{UUID(source['chunk_id'])}")
        r.raise_for_status()
        child = Fragment.model_validate(r.json())
        if (str(child.knowledge_base_id) != expected or str(child.document_id) != source["doc_id"]
                or str(child.chunk_id) != source["chunk_id"] or child.chunk_type != "child"
                or child.content.strip() != source["text"]):
            raise ValueError("Citation changed")
        parent_text = await parent(http, child)
        doc = await http.get(f"knowledge/documents/{child.document_id}")
        doc.raise_for_status()
        meta = doc.json()
        if (meta.get("id") != source["doc_id"] or meta.get("knowledge_base_id") != expected
                or meta.get("status") != "completed"):
            raise ValueError("Document changed")
        return {**source, "parent_content": parent_text, "document_version": meta.get("version"),
                "document_updated_at": meta.get("updated_at")}


async def search(req):
    kb = mapped(req.tenant_id, req.kb_id)
    async with asyncio.timeout(20), client() as http:
        response = await http.post("search", params={"query": req.query, "top_k": req.top_k,
                                                      "knowledge_base_id": kb})
        response.raise_for_status()
        data = Response.model_validate(response.json())
    if str(data.knowledge_base_id) != kb or data.query != req.query:
        raise ValueError("Search scope mismatch")
    documents = {}

    def convert(c):
        if str(c.knowledge_base_id) != kb or c.chunk_type != "child":
            raise ValueError("Child scope mismatch")
        if documents.setdefault(c.chunk_id, c.document_id) != c.document_id:
            raise ValueError("Conflicting document for chunk")
        pages = c.page_numbers or ([c.page_number] if c.page_number else [])
        location = " / ".join(c.heading_path)
        if pages:
            location += " · 第" + "、".join(map(str, pages)) + "页"
        return Hit(tenant_id=req.tenant_id, kb_id=req.kb_id, doc_id=str(c.document_id),
                   chunk_id=str(c.chunk_id), title=c.title, text=c.content, rank=c.rank,
                   score=c.score, location=location.strip(" ·")[:256] or f"片段 {c.chunk_index + 1}")

    return SearchOut(request_id=req.request_id, vector=[convert(c) for c in data.vector_results],
                     bm25=[convert(c) for c in data.bm25_results])

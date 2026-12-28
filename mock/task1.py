"""Offline subset of Knowledge Hub 0.2.0; UUIDs are synthetic."""
from uuid import UUID, uuid5, NAMESPACE_URL

from fastapi import FastAPI, HTTPException, Query

from backend.app.ai.mock_search import local_search
from backend.app.schemas import SearchIn
from backend.app.services.knowledge_hub import Response

app = FastAPI(title="知识中枢离线契约样例", version="0.2.0")
KB = "00000000-0000-4000-8000-000000000001"


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/knowledge/bases")
def bases():
    return [{"id": KB, "name": "教学样本"}]


@app.post("/search", response_model=Response)
def search(query: str, knowledge_base_id: UUID = UUID(KB), top_k: int = Query(5, ge=1, le=100)):
    if str(knowledge_base_id) != KB:
        raise HTTPException(404)
    if not query.strip():
        raise HTTPException(422)
    req = SearchIn(request_id="mock", tenant_id="demo", user_id="mock", kb_id="hr",
                   query=query, top_k=min(top_k, 20))
    data = local_search(req)

    def child(c):
        return dict(knowledge_base_id=KB, document_id=str(uuid5(NAMESPACE_URL, c.doc_id)),
                    chunk_id=str(uuid5(NAMESPACE_URL, c.chunk_id)), parent_id=None,
                    chunk_type="child", title=c.title, content=c.text, chunk_index=0,
                    page_numbers=[], page_number=None, heading_path=[c.location],
                    rank=c.rank, score=c.score)

    return dict(query=query.strip(), knowledge_base_id=KB, vector_results=list(map(child, data.vector)),
                bm25_results=list(map(child, data.bm25)))

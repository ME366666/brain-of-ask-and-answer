"""跨模块契约。修改字段时运行 python -m scripts.contracts。"""
from typing import Literal, TypedDict
from pydantic import BaseModel, ConfigDict, Field

class DTO(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

class Identity(DTO):
    tenant_id: str
    user_id: str
    kb_ids: list[str]

class Ask(DTO):
    kb_id: str = Field(min_length=1, max_length=80)
    question: str = Field(min_length=1, max_length=1000)
    session_id: str | None = Field(default=None, max_length=64)

class Chunk(DTO):
    tenant_id: str
    kb_id: str
    doc_id: str
    chunk_id: str
    title: str
    location: str
    text: str = Field(min_length=1, max_length=5000)

class Hit(Chunk):
    rank: int = Field(ge=1)
    score: float

class SearchIn(DTO):
    request_id: str
    tenant_id: str
    user_id: str
    kb_id: str
    query: str = Field(min_length=1, max_length=2000)
    top_k: int = Field(default=5, ge=1, le=20)

class SearchOut(DTO):
    request_id: str
    bm25: list[Hit]
    vector: list[Hit]

class Result(DTO):
    request_id: str
    session_id: str
    status: Literal["answered", "refused", "timeout", "unavailable", "budget"]
    answer: str
    citations: list[Chunk]
    rounds: int
    trace: list[str]

class QAState(TypedDict, total=False):
    actor: Identity
    request_id: str
    session_id: str
    kb_id: str
    question: str
    previous: str
    query: str
    rounds: int
    used: int
    hits: SearchOut
    evidence: list[Chunk]
    draft: str
    claims: list[dict]
    failure: str
    tried: list[tuple[str, str, str]]
    verified: bool
    reason: str
    answer: str

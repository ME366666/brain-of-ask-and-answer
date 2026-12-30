"""跨模块契约。修改字段时运行 python -m scripts.contracts。"""
from typing import Literal, TypedDict
from pydantic import model_validator, BaseModel, ConfigDict, Field

class DTO(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

class Identity(DTO):
    tenant_id: str
    user_id: str
    kb_ids: list[str]

class Ask(DTO):
    mode: Literal["deepseek", "extract"] | None = None
    kb_id: str = Field(min_length=1, max_length=80)
    question: str = Field(min_length=1, max_length=1000)
    session_id: str | None = Field(default=None, min_length=1, max_length=64)

class Chunk(DTO):
    tenant_id: str = Field(min_length=1, max_length=256)
    kb_id: str = Field(min_length=1, max_length=256)
    doc_id: str = Field(min_length=1, max_length=256)
    chunk_id: str = Field(min_length=1, max_length=256)
    title: str = Field(min_length=1, max_length=256)
    location: str = Field(min_length=1, max_length=256)
    text: str = Field(min_length=1, max_length=5000)

class Hit(Chunk):
    rank: int = Field(ge=1)
    score: float = Field(allow_inf_nan=False)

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

Status = Literal["answered", "refused", "timeout", "unavailable", "budget"]


class Step(DTO):
    node: str
    round: int
    ms: int
    detail: str


class AgentReport(DTO):
    steps: list[Step]
    calls: int
    tokens: int
    elapsed_ms: int
    mode: str
    outcome: str


class Result(DTO):
    agent: AgentReport | None = None
    request_id: str
    session_id: str
    status: Status
    answer: str
    citations: list[Chunk]
    rounds: int
    trace: list[str]

class QAState(TypedDict, total=False):
    mode: str
    managed_corpus: bool
    scopes: tuple[str, ...]
    batches: list[SearchOut]
    rerank_enabled: bool
    actor: Identity
    request_id: str
    session_id: str
    kb_id: str
    question: str
    previous: str
    query: str
    resolved: str
    top_k: int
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


class Trace(DTO):
    request_id: str
    trace: list[str]
    retries: int
    status: Status | Literal["interrupted"]
    cause: str
    latency_ms: int | None
    search: str | None
    generation: str | None
    model: str | None
    token_usage: int | None
    extract_chars: int | None


class EvaluationIn(DTO):
    rerank_enabled: bool = True
    previous_question: str = Field(default="", max_length=1000)
    kb_id: str = Field(min_length=1, max_length=80)
    question: str = Field(min_length=1, max_length=1000)
    top_k: int = Field(default=5, ge=1, le=20)


class Source(DTO):
    doc_id: str
    chunk_id: str


class Candidate(Source):
    rank: int
    bm25_rank: int | None
    vector_rank: int | None


class Context(Source):
    title: str
    location: str
    text: str


class Attempt(DTO):
    query: str
    retrieved: list[Candidate] = Field(default_factory=list)
    contexts: list[Context] = Field(default_factory=list)


class EvaluationOut(Trace):
    rerank_enabled: bool = True
    previous_question: str = ""
    question: str
    kb_id: str
    top_k: int
    attempts: list[Attempt]
    answer: str
    citations: list[Context]


class BaseCreate(DTO):
    name: str = Field(min_length=1, max_length=80)
    description: str = Field(default="", max_length=1000)


class BaseInfo(BaseCreate):
    id: str
    local_only: bool | None = None


class BaseEdit(DTO):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    description: str | None = Field(default=None, max_length=1000)

    @model_validator(mode="after")
    def check_changes(self):
        if not self.model_fields_set or any(getattr(self, key) is None for key in self.model_fields_set):
            raise ValueError("请提供名称或说明，字段不能为 null")
        return self

"""普通请求只记录执行摘要。仅显式授权的评测收集候选名次和正文。"""
from dataclasses import dataclass, field
from uuid import uuid4

from .. import config, retrieval
from ..graph import events
from ..schemas import (Attempt, Candidate, Context, EvaluationIn, EvaluationOut,
                       Identity, QAState, Result, Trace)


def context(chunk):
    return Context(**chunk.model_dump(include=set(Context.model_fields)))


@dataclass
class Run:
    evaluation: bool = False
    attempts: list[Attempt] = field(default_factory=list)
    summary: Trace | None = None

    def observe(self, node: str, state: QAState):
        if not self.evaluation:
            return
        if node == "rewrite":
            self.attempts.append(Attempt(query=state["query"]))
        elif node == "retrieve" and not state.get("reason"):
            hits = state["hits"]
            bm, vec = ({(h.doc_id, h.chunk_id): h.rank for h in channel}
                       for channel in (hits.bm25, hits.vector))
            for rank, c in enumerate(retrieval.rrf(hits)[:state["top_k"]], 1):
                key = c.doc_id, c.chunk_id
                self.attempts[-1].retrieved.append(Candidate(
                    doc_id=c.doc_id, chunk_id=c.chunk_id, rank=rank,
                    bm25_rank=bm.get(key), vector_rank=vec.get(key)))
        elif node == "rerank":
            self.attempts[-1].contexts = [context(c) for c in state["evidence"]]

    def finish(self, result: Result, state: QAState, latency_ms: int):
        online = config.online_for(state["kb_id"])
        search = config.MODE
        if config.course_hub_id(state["actor"].tenant_id, state["kb_id"]):
            search = "http"
        self.summary = Trace(
            request_id=result.request_id, trace=result.trace, retries=max(0, result.rounds - 1),
            status=result.status, cause=state.get("failure") or result.status,
            latency_ms=latency_ms, search=search, generation=config.GENERATION if online else "extract",
            model=config.MODEL if online else None, token_usage=state["used"] if online else None,
            extract_chars=None if online else state["used"])


async def evaluate(actor: Identity, body: EvaluationIn, *, managed=False) -> EvaluationOut:
    run = Run(evaluation=True)
    initial = QAState(managed_corpus=managed, actor=actor, request_id=uuid4().hex, session_id=uuid4().hex,
                      previous=body.previous_question, rounds=0, used=0, reason="",
                      **body.model_dump(exclude={"previous_question"}))
    async for kind, result in events(initial, run):
        if kind == "result":
            return EvaluationOut(**run.summary.model_dump(), **body.model_dump(),
                                 attempts=run.attempts, answer=result.answer,
                                 citations=[context(c) for c in result.citations])
    raise RuntimeError("Graph ended without result")

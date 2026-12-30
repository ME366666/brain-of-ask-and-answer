"""A 维护图和路由。节点仅返回更新部分，禁止向客户端转发原始 state。"""
import asyncio
import logging
from time import perf_counter
import httpx
from langgraph.graph import START, END, StateGraph
from . import config, generation, retrieval, validation, deepseek
from .ai.queries import resolve, variants
from .schemas import QAState, SearchIn, Result

log = logging.getLogger("uvicorn.error")
REASONS = {
    "model_auth": "模型凭据无效或没有访问权限，请检查本机配置。",
    "model_balance": "模型服务额度不足，请联系项目负责人。",
    "model_rate": "模型服务繁忙，请稍后重试。",
    "model_timeout": "模型服务超时，请稍后重试。",
    "model_protocol": "模型返回格式异常，请检查配置后重试。",
    "model_unavailable": "暂时无法连接模型服务，请稍后重试。",
    "refused": "当前知识库中未找到足够依据，请补充条件或核对制度原文。",
    "timeout": "检索超时，请稍后重试。",
    "unavailable": "检索服务异常，请稍后重试。",
    "budget": "已达到本次生成预算，无法给出可靠答复。",
}

def rewrite(state: QAState):
    # 检索可以放宽措辞。精排、生成和复核始终看完整问题，防止重试丢掉限定条件。
    resolved = resolve(state["question"], state["previous"])
    query = variants(resolved)[state["rounds"]]
    return {"query": query, "resolved": resolved, "rounds": state["rounds"] + 1, "verified": False,
            "reason": "", "failure": "", "claims": [], "draft": "", "evidence": []}

async def search(state: QAState):
    async def lookup(kb):
        req = SearchIn(request_id=state["request_id"], user_id=state["actor"].user_id,
                       tenant_id=state["actor"].tenant_id, kb_id=kb,
                       query=state["query"], top_k=state.get("top_k", 5))
        if state.get("managed_corpus") and config.MODE == "local":
            from .services import library
            if await library.scope(req.tenant_id, req.kb_id).exists():
                return await library.search(req)
        return await retrieval.retrieve(req)

    try:
        if state.get("scopes"):
            # Keep the non-agent workflow available for offline installations.
            limit = asyncio.Semaphore(4)

            async def bounded(kb):
                async with limit:
                    return await lookup(kb)

            return {"batches": await asyncio.gather(*(bounded(kb) for kb in state["scopes"]))}
        return {"hits": await lookup(state["kb_id"])}
    except (httpx.TimeoutException, TimeoutError):
        return {"reason": "timeout"}
    except (ValueError, OSError, httpx.HTTPError):
        return {"reason": "unavailable"}

async def rank(state: QAState):
    try:
        if state.get("scopes"):
            batches = state["batches"]
            if config.MODE == "mock":
                return {"evidence": [c for hits in batches for c in retrieval.rerank(state["resolved"], hits)][:2]}
            candidates = retrieval.fused(batches)
            if config.DASH_ON:
                from .ai.course_models import rerank
                return {"evidence": await rerank(state["resolved"], candidates)}
            return {"evidence": await asyncio.to_thread(retrieval.local.rerank, state["resolved"], candidates,
                                                       online=config.request_online(state))}
        if not state.get("rerank_enabled", True):
            from .ai import local
            hits = state["hits"]
            return {"evidence": local.rerank(state["resolved"], retrieval.rrf(hits),
                                             hits=hits, rerank_enabled=False, online=config.request_online(state))}
        if config.DASH_ON:
            from .ai.course_models import rerank
            return {"evidence": await rerank(state["resolved"], retrieval.rrf(state["hits"]))}
        return {"evidence": retrieval.rerank(state["resolved"], state["hits"], online=config.request_online(state))}
    except Exception as exc:
        if not config.DASH_ON and config.RETRIEVAL_ENGINE != "bge":
            raise
        log.error("rerank failed: %s", type(exc).__name__)
        return {"evidence": [], "reason": "unavailable"}

def model_error(error: deepseek.ModelFailure, budget: deepseek.TokenBudget):
    kind = str(error)
    status = {"model_timeout": "timeout", "budget": "budget"}.get(kind, "unavailable")
    return {"reason": status, "failure": kind, "used": budget.used,
            "verified": False, "draft": "", "claims": []}


async def generate(state: QAState):
    evidence = state["evidence"]
    if not evidence:
        return {"draft": "", "claims": []}
    if not config.request_online(state):
        draft = await generation.chain.ainvoke(evidence)
        size = len(draft)
        if size > config.ROUND_LIMIT or state["used"] + size > config.TOTAL_LIMIT:
            return {"reason": "budget", "draft": ""}
        return {"used": state["used"] + size, "draft": draft}

    # 补查仍返回同一批依据时，不重复计费。证据内容变化才再次调用。
    signature = [(c.doc_id, c.chunk_id, c.text) for c in evidence]
    if signature == state.get("tried"):
        return {"reason": "refused"}
    budget = deepseek.TokenBudget(state["used"])
    try:
        claims = await deepseek.draft(state["resolved"], evidence, budget)
    except deepseek.ModelFailure as error:
        return model_error(error, budget)
    return {"claims": [c.model_dump() for c in claims], "used": budget.used, "tried": signature}


async def verify(state: QAState):
    if not config.request_online(state):
        passed = validation.supported(state["draft"], state["evidence"])
        return {"verified": passed, "answer": state["draft"] if passed else ""}

    claims = [deepseek.Claim.model_validate(c) for c in state["claims"]]
    if not generation.grounded(claims, state["evidence"]):
        return {"verified": False, "answer": "", "claims": []}
    budget = deepseek.TokenBudget(state["used"])
    try:
        passed = await deepseek.audit(state["resolved"], claims, state["evidence"], budget)
    except deepseek.ModelFailure as error:
        return model_error(error, budget)
    if not passed:
        return {"verified": False, "answer": "", "claims": [], "used": budget.used}
    answer, cited = generation.render(claims, state["evidence"])
    return {"verified": True, "answer": answer, "evidence": cited,
            "claims": [], "used": budget.used}


def fallback(state: QAState):
    reason = state.get("reason") or "refused"
    if not state.get("reason") and state["used"] >= config.TOTAL_LIMIT:
        reason = "budget"
    message = REASONS[state.get("failure") or reason]
    if reason == "refused" and "提前" in state.get("resolved", "") and "天" in state["resolved"]:
        message = "当前知识库中未找到足够依据，无法确认需提前多少天，请核对相关规定。"
    return {"reason": reason, "answer": message, "draft": "", "claims": [], "evidence": []}

def route(state: QAState):
    if state["verified"]:
        return END
    if state.get("reason") or state["rounds"] >= config.MAX_ROUNDS or state["used"] >= config.TOTAL_LIMIT:
        return "fallback"
    return "rewrite"

def compile_graph():
    graph = StateGraph(QAState)
    for name, fn in [("rewrite", rewrite), ("retrieve", search), ("rerank", rank),
                     ("generate", generate), ("verify", verify), ("fallback", fallback)]:
        graph.add_node(name, fn)
    graph.add_edge(START, "rewrite")
    graph.add_edge("rewrite", "retrieve")
    graph.add_conditional_edges("retrieve", lambda s: "fallback" if s["reason"] else "rerank",
                               ["fallback", "rerank"])
    graph.add_conditional_edges("rerank", lambda s: "fallback" if s["reason"] else "generate",
                                ["fallback", "generate"])
    graph.add_conditional_edges("generate", lambda s: "fallback" if s["reason"] else "verify",
                               ["fallback", "verify"])
    graph.add_conditional_edges("verify", route, [END, "rewrite", "fallback"])
    graph.add_edge("fallback", END)
    return graph.compile()

workflow = compile_graph()

async def events(initial: QAState, record=None):
    # The diagnostic evaluation contract expects legacy Attempt records.
    if config.AGENTIC and not getattr(record, "evaluation", False):
        from .agent import execute
        async for event in execute(initial, record):
            yield event
        return
    started = perf_counter()
    trace = []
    state = dict(initial)
    async for updates in workflow.astream(initial, stream_mode="updates"):
        for node, delta in updates.items():
            trace.append(node)
            state.update(delta or {})
            if record is not None:
                record.observe(node, state)
            yield "progress", {"node": node, "round": state["rounds"],
                               "request_id": state["request_id"], "session_id": state["session_id"]}
    result = Result(request_id=state["request_id"], session_id=state["session_id"],
                    trace=trace, rounds=state["rounds"], status=state["reason"] or "answered",
                    answer=state["answer"], citations=state["evidence"])
    if record is not None:
        record.finish(result, state, round(1000 * (perf_counter() - started)))
    log.info("request=%s status=%s cause=%s mode=%s usage=%d rounds=%d trace=%s",
             result.request_id, result.status, state.get("failure") or result.status,
             state.get("mode", config.GENERATION), state["used"], result.rounds, ",".join(trace))
    yield "result", result

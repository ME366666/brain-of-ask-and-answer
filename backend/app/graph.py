"""A 维护图和路由。节点仅返回更新部分，禁止向客户端转发原始 state。"""
import logging
import httpx
from langgraph.graph import START, END, StateGraph
from . import config, generation, retrieval, validation, deepseek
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
    question = state["question"]
    previous = state["previous"]
    if (("他们" in question or "提前" in question) and "假" not in question
            and ("年假" in previous or "年休假" in previous)):
        question = ("试用期员工" if "试用期" in previous else "员工") + "申请年假，" + question
    if state["rounds"] and "年休假" in question:
        question = question.replace("年休假", "年假")
    return {"query": question, "rounds": state["rounds"] + 1, "verified": False,
            "reason": "", "failure": "", "claims": [], "draft": "", "evidence": []}

async def search(state: QAState):
    req = SearchIn(request_id=state["request_id"], user_id=state["actor"].user_id,
                   tenant_id=state["actor"].tenant_id, kb_id=state["kb_id"], query=state["query"])
    try:
        return {"hits": await retrieval.retrieve(req)}
    except httpx.TimeoutException:
        return {"reason": "timeout"}
    except (ValueError, httpx.HTTPError):
        return {"reason": "unavailable"}

def rank(state: QAState):
    return {"evidence": retrieval.rerank(state["query"], state["hits"])}

def model_error(error: deepseek.ModelFailure, budget: deepseek.TokenBudget):
    kind = str(error)
    status = {"model_timeout": "timeout", "budget": "budget"}.get(kind, "unavailable")
    return {"reason": status, "failure": kind, "used": budget.used,
            "verified": False, "draft": "", "claims": []}


async def generate(state: QAState):
    evidence = state["evidence"]
    if not evidence:
        return {"draft": ""}
    if config.GENERATION == "extract":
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
        claims = await deepseek.draft(state["query"], evidence, budget)
    except deepseek.ModelFailure as error:
        return model_error(error, budget)
    return {"claims": [c.model_dump() for c in claims], "used": budget.used, "tried": signature}


async def verify(state: QAState):
    if config.GENERATION == "extract":
        passed = validation.supported(state["draft"], state["evidence"])
        return {"verified": passed, "answer": state["draft"] if passed else ""}

    claims = [deepseek.Claim.model_validate(c) for c in state["claims"]]
    if not generation.grounded(claims, state["evidence"]):
        return {"verified": False, "answer": "", "claims": []}
    budget = deepseek.TokenBudget(state["used"])
    try:
        passed = await deepseek.audit(state["query"], claims, state["evidence"], budget)
    except deepseek.ModelFailure as error:
        return model_error(error, budget)
    if not passed:
        return {"verified": False, "answer": "", "claims": [], "used": budget.used}
    answer, cited = generation.render(claims, state["evidence"])
    return {"verified": True, "answer": answer, "evidence": cited,
            "claims": [], "used": budget.used}


def fallback(state: QAState):
    reason = state.get("reason") or "refused"
    return {"reason": reason, "answer": REASONS[state.get("failure") or reason], "draft": "", "claims": [], "evidence": []}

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
    graph.add_edge("rerank", "generate")
    graph.add_conditional_edges("generate", lambda s: "fallback" if s["reason"] else "verify",
                               ["fallback", "verify"])
    graph.add_conditional_edges("verify", route, [END, "rewrite", "fallback"])
    graph.add_edge("fallback", END)
    return graph.compile()

workflow = compile_graph()

async def events(initial: QAState):
    trace = []
    state = dict(initial)
    async for updates in workflow.astream(initial, stream_mode="updates"):
        for node, delta in updates.items():
            trace.append(node)
            state.update(delta or {})
            yield "progress", {"node": node, "round": state["rounds"],
                               "request_id": state["request_id"], "session_id": state["session_id"]}
    result = Result(request_id=state["request_id"], session_id=state["session_id"],
                    trace=trace, rounds=state["rounds"], status=state["reason"] or "answered",
                    answer=state["answer"], citations=state["evidence"])
    log.info("request=%s status=%s cause=%s mode=%s usage=%d rounds=%d trace=%s",
             result.request_id, result.status, state.get("failure") or result.status,
             config.GENERATION, state["used"], result.rounds, ",".join(trace))
    yield "result", result

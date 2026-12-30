"""V1.2: a bounded LangGraph. Only public step summaries leave the graph."""
import asyncio
import re
from dataclasses import dataclass, field
from time import perf_counter

import httpx
from langgraph.graph import END, START, StateGraph

from . import config, deepseek, generation, planning, retrieval, validation
from .ai.queries import variants
from .ai import tables
from .graph import REASONS
from .schemas import AgentReport, Result, SearchIn, Step


@dataclass
class Work:
    request: dict
    online: bool
    budget: deepseek.TokenBudget = field(default_factory=deepseek.TokenBudget)
    text: str = ""
    tasks: list = field(default_factory=list)
    pending: list = field(default_factory=list)
    found: dict = field(default_factory=dict)
    batches: dict = field(default_factory=dict)
    seen: set = field(default_factory=set)
    evidence: list = field(default_factory=list)
    claims: list = field(default_factory=list)
    rounds: int = 0
    hint: str = ""
    draft: str = ""
    detail: str = ""
    next: str = ""
    answer: str = ""
    outcome: str = ""
    status: str = ""
    failure: str = ""
    corrected: bool = False
    conflict: bool = False
    exact: set = field(default_factory=set)

    def move(self, target, detail):
        self.next, self.detail = target, detail

    def finish(self, status, answer, outcome="", failure=""):
        self.status, self.answer = status, answer
        self.outcome, self.failure = outcome or status, failure
        if status != "answered":
            self.evidence = []
        self.move(END, {"answered":"已核对回答和引用", "partial":"已核对有依据的部分",
                        "clarify":"需要补充问题条件", "conflict":"证据冲突，暂停作答",
                        "refused":"没有充分依据"}.get(self.outcome, "已停止执行"))

    def clarify(self):
        self.finish("refused", "请补充要查询的制度、假别或适用人群，单次最多查询四项。", "clarify")


async def plan(w):
    q = w.request
    question = tables.context(q["question"], q["previous"])
    w.text, ambiguous = planning.understand(question, q["previous"])
    if ambiguous:
        return w.clarify()
    w.tasks = await planning.planner.ainvoke((w.text, w.online, w.budget))
    if not w.tasks:
        return w.clarify()
    w.pending = list(range(len(w.tasks)))
    w.move("retrieve", ("已结合上文 · " if w.text != q["question"] else "") +
           f"{len(w.tasks)} 项检索任务 · " + " / ".join(t[:50] for t in w.tasks))


def queries(w, i):
    task = w.tasks[i]
    if w.rounds == 1:
        return list(dict.fromkeys(variants(task))) if config.MODE in ("local", "course") else [task]
    if w.hint and i == w.pending[0]:
        rewritten = w.hint
    elif w.conflict:
        rewritten = task + " 适用范围 有效版本 生效日期"
    else:
        aspect = next((tag for pat, tag in [
            ("提前|多久", "提前申请 工作日 期限"), ("审批|谁批", "审批人 权限"),
            ("材料|证明", "所需附件 凭证"), ("多少天|几天", "天数 休假时长"),
            ("工资|薪", "薪酬 发放标准"), ("申请|办理", "办理步骤 流程")
        ] if re.search(pat, task)), "适用条件 制度条款")
        rewritten = variants(task)[1] + " " + aspect
    if (i, rewritten) in w.seen:
        rewritten = next(candidate for candidate in (
            "适用条件及例外 " + task, "申请要求和时间范围 " + task, "制度原文 " + task,
            "相关条款 " + task, "管理办法 " + task) if (i, candidate) not in w.seen)
    return [rewritten[:2000]]


async def across_libraries(w):
    """Search each authorized corpus separately, then rank once per subquestion."""
    from .services import library
    req = w.request
    actor = req["actor"]
    tenant = actor.tenant_id
    corpora = {}
    for kb in req["scopes"]:
        local = config.MODE == "local" or (config.BGE_COURSE and not config.course_hub_id(tenant, kb))
        corpora[kb] = await library.rows(tenant, kb) if local else None

    limit = asyncio.Semaphore(4)

    async def search(kb, query, hypothesis):
        request = SearchIn(request_id=req["request_id"], user_id=actor.user_id, tenant_id=tenant,
                           kb_id=kb, query=query, top_k=req.get("top_k", 5))
        async with limit:
            if corpora[kb] is None:
                return await retrieval.retrieve(request)
            hits = await asyncio.to_thread(retrieval.local.search, request, corpora[kb], hypothesis=hypothesis)
            return retrieval.validate_hits(request, hits)

    w.batches = {}
    for i in w.pending:
        task = w.tasks[i]
        exact, targets = [], []
        for kb, rows in corpora.items():
            selected = tables.lookup(task, rows, kb == config.ENTERPRISE_ID) if rows is not None else None
            if selected is None:
                targets.append(kb)
            else:
                exact.extend(tables.eligible(task, selected) if kb == config.ENTERPRISE_ID else selected)
        if exact:
            w.exact.add(i)
            w.batches[i] = None, exact
            continue
        group = [q for q in queries(w, i) if (i, q) not in w.seen]
        if not group or not targets:
            continue
        w.seen.update((i, q) for q in group)
        hypothesis = ""
        if config.RETRIEVAL_ENGINE == "bge" and config.HYDE_MODE == "qwen" and task in group and any(corpora[k] for k in targets):
            from .ai import hyde
            hypothesis = await asyncio.to_thread(hyde.hypothesis, task)
        hits = await asyncio.gather(*(search(k, q, hypothesis if q == task else "")
                                      for q in group for k in targets))
        docs = retrieval.fused(hits)
        docs = [c for c in docs if c.kb_id != config.ENTERPRISE_ID or tables.eligible(task, [c])]
        # Local scores are normalized per library. Avoid boosting the first library.
        w.batches[i] = hits, docs
    count = sum(len(docs) for _, docs in w.batches.values())
    w.move("rerank", f"跨库检索 · {len(corpora)} 个授权库 · {len(w.batches)} 项 · {count} 个候选片段")


async def retrieve(w):
    w.rounds += 1
    req = w.request
    if req.get("scopes"):
        return await across_libraries(w)
    actor = req["actor"]
    from .services import library
    lookup = retrieval.retrieve
    if config.MODE == "local" and req.get("managed_corpus"):
        if await library.scope(actor.tenant_id, req["kb_id"]).exists():
            lookup = library.search

    async def search(query, original):
        request = SearchIn(request_id=req["request_id"], user_id=actor.user_id,
                                     tenant_id=actor.tenant_id, kb_id=req["kb_id"],
                                     query=query, top_k=req.get("top_k", 5))
        if config.BGE_COURSE and course_local and not original:
            # Rewritten variants already expand the question. Reserve HyDE for the original.
            from .services.course_search import search as course_search
            return retrieval.validate_hits(request, await course_search(request, hypothesis=""))
        return await lookup(request)

    w.batches = {}
    rows = None
    # Avoid a second full course database read for ordinary semantic searches.
    course_local = config.MODE == "course" and not config.course_hub_id(actor.tenant_id, req["kb_id"])
    course_table = course_local and any(
        tables.CODE.search(w.tasks[i]) or re.search("灯|闪|亮|灭|常绿|常红", w.tasks[i])
        for i in w.pending
    )
    if (course_local and req["kb_id"] == config.ENTERPRISE_ID) or course_table or (config.MODE == "local" and (req["kb_id"] == config.ENTERPRISE_ID or lookup == library.search)):
        rows = await library.rows(actor.tenant_id, req["kb_id"])
    for i in w.pending:
        if rows is not None:
            selected = tables.lookup(w.tasks[i], rows, req["kb_id"] == config.ENTERPRISE_ID)
            if selected is not None:
                w.exact.add(i)
                w.batches[i] = (None, selected)
                continue
        group = [q for q in queries(w, i) if (i, q) not in w.seen]
        if group:
            w.seen.update((i, q) for q in group)
            hits = await asyncio.gather(*(search(q, q == w.tasks[i]) for q in group))
            w.batches[i] = hits[0], retrieval.fused(hits)
    count = sum(len(batch[1]) for batch in w.batches.values())
    direct = sum(hits is None for hits,_ in w.batches.values())
    detail = f"精确查询 {direct} 项 · " if direct else ""
    w.move("rerank", detail + f"检索 {len(w.batches)} 项 · 共 {count} 个候选片段")


async def rerank(w):
    for i, (hits, docs) in w.batches.items():
        if w.request["kb_id"] == config.ENTERPRISE_ID:
            docs = tables.eligible(w.tasks[i], docs)
        if hits is None:
            chosen = docs
        elif config.DASH_ON:
            from .ai.course_models import rerank as remote_rerank
            chosen = await remote_rerank(w.tasks[i], docs)
        elif config.MODE == "mock":
            chosen = [c for batch in (hits if isinstance(hits, list) else [hits])
                      for c in retrieval.rerank(w.tasks[i], batch)][:2]
        else:
            chosen = await asyncio.to_thread(retrieval.local.rerank, w.tasks[i], docs, hits=None if isinstance(hits, list) else hits, online=w.online)
        if chosen:
            w.found[i] = chosen
            # Check for a contradictory copy even when the ranker retained only one source.
            if any(planning.conflicting([hit, c]) for hit in chosen for c in docs
                   if (c.kb_id, c.doc_id) != (hit.kb_id, hit.doc_id)):
                w.conflict = True
    unique = {}
    for i in range(len(w.tasks)):
        for c in w.found.get(i, []):
            key = (c.kb_id, c.doc_id, c.chunk_id)
            if unique.setdefault(key, c) != c:
                w.conflict = True
    w.evidence = list(unique.values())
    sources = f"来自 {len({c.kb_id for c in w.evidence})} 个库 · " if w.request.get("scopes") else ""
    w.move("assess", sources + f"累计保留 {len(w.evidence)} 个片段 · 覆盖 {len(w.found)}/{len(w.tasks)} 项")


async def assess(w):
    missing = [i for i in range(len(w.tasks)) if i not in w.found]
    w.hint = ""
    if w.conflict or planning.conflicting(w.evidence):
        if w.rounds == 1:
            w.conflict = True
            w.pending = list(range(len(w.tasks)))
            return w.move("retrieve", "发现数值不一致，补查版本与适用范围")
        return w.finish("refused", "资料中的规定存在冲突，尚不能确认适用版本，请核对生效日期。", "conflict")
    if w.online and (missing or len(w.tasks)>1 or len(w.evidence)>1) and w.budget.calls < config.MAX_CALLS-2:
        review = await planning.decide(planning.Review, planning.REVIEW, {
            "tasks": w.tasks, "round": w.rounds,
            "evidence": {str(i+1):[c.text[:500] for c in docs] for i, docs in w.found.items()}
        }, w.budget)
        if review.action == "clarify":
            return w.clarify()
        if review.action == "stop":
            return w.finish("refused", REASONS["refused"])
        if review.action in ("search", "conflict"):
            if any(i < 1 or i > len(w.tasks) for i in review.missing):
                raise deepseek.ModelFailure("model_protocol")
            missing = sorted(set(missing + [i-1 for i in review.missing])) or list(range(len(w.tasks)))
            if review.action == "conflict":
                w.conflict = True
            w.hint = review.query.strip()
    if missing:
        w.pending = [i for i in missing if i not in w.exact]
        if w.rounds < config.MAX_ROUNDS and w.pending and w.batches:
            names = "、".join(w.tasks[i][:32] for i in w.pending)
            return w.move("retrieve", "需要补查 · " + names)
        w.pending = missing
        if w.conflict or any(i in w.found for i in missing):
            return w.finish("refused", REASONS["refused"], "conflict" if w.conflict else "refused")
        if not w.evidence:
            return w.finish("refused", REASONS["refused"])
        return w.move("generate", "仅回答已有依据的部分")
    w.pending = []
    w.move("generate", "已找到每项任务的依据")


async def generate(w):
    if w.online:
        if w.budget.calls > config.MAX_CALLS-2:
            raise deepseek.ModelFailure("budget")
        prompt = w.text if not w.pending else "仅回答有证据的问题：" + "；".join(
            t for i,t in enumerate(w.tasks) if i not in w.pending)
        if w.corrected:
            prompt += "（重新严格核对数字、人群和逐字引文，逐项作答。）"
        w.claims = await deepseek.draft(prompt, w.evidence, w.budget)
    else:
        w.draft = await generation.chain.ainvoke(w.evidence)
        if len(w.draft) > config.TOTAL_LIMIT:
            raise deepseek.ModelFailure("budget")
    w.move("verify", "已生成待核对答复" if not w.corrected else "已依据原文重新生成")


async def verify(w):
    if w.online:
        passed = generation.grounded(w.claims, w.evidence)
        if passed:
            question = "；".join(t for i,t in enumerate(w.tasks) if i not in w.pending)
            passed = await deepseek.audit(question, w.claims, w.evidence, w.budget)
        if not passed:
            if not w.corrected and w.budget.calls <= config.MAX_CALLS-2:
                w.corrected = True
                return w.move("generate", "引用或结论未通过复核，按原文纠正")
            return w.finish("refused", REASONS["refused"])
        answer, w.evidence = generation.render(w.claims, w.evidence)
    else:
        if not validation.supported(w.draft, w.evidence):
            return w.finish("refused", REASONS["refused"])
        answer = w.draft
    if w.pending:
        answer += "\n尚无充分依据的部分：" + "、".join(w.tasks[i] for i in w.pending)
    w.finish("answered", answer, "partial" if w.pending else "answered")


def node(fn):
    async def run(state):
        w = state["work"]
        try:
            await fn(w)
        except tables.NeedDetail as exc:
            w.finish("refused", str(exc), "clarify")
        except deepseek.ModelFailure as error:
            code = str(error)
            status = {"budget":"budget", "model_timeout":"timeout"}.get(code, "unavailable")
            w.finish(status, REASONS[code], failure=code)
        except (TimeoutError, httpx.TimeoutException):
            w.finish("timeout", REASONS["timeout"])
        except (OSError, ValueError, httpx.HTTPError):
            w.finish("unavailable", REASONS["unavailable"])
        return {"work": w}
    return run


def compile_agent():
    g = StateGraph(dict)
    g.add_edge(START, "plan")
    for fn, targets in [(plan, ["retrieve"]), (retrieve, ["rerank"]), (rerank, ["assess"]),
                        (assess, ["retrieve", "generate"]), (generate, ["verify"]), (verify, ["generate"])]:
        g.add_node(fn.__name__, node(fn))
        g.add_conditional_edges(fn.__name__, lambda s: s["work"].next, targets + [END])
    return g.compile()


workflow = compile_agent()


async def execute(initial, record):
    started = last = perf_counter()
    w = Work(initial, config.request_online(initial))
    ids = {key: initial[key] for key in ("request_id", "session_id")}
    steps = []
    async for update in workflow.astream({"work": w}, stream_mode="updates"):
        name = next(iter(update))
        now = perf_counter()
        step = Step(node=name, round=w.rounds, ms=round((now-last)*1000), detail=w.detail)
        last = now
        steps.append(step)
        yield "progress", dict(**ids, **step.model_dump())
    report = AgentReport(steps=steps, calls=w.budget.calls, tokens=w.budget.used,
                         elapsed_ms=round((perf_counter()-started)*1000),
                         mode=config.GENERATION if w.online else "extract", outcome=w.outcome)
    result = Result(**ids, status=w.status, answer=w.answer, citations=w.evidence,
                    rounds=w.rounds, trace=[s.node for s in steps], agent=report)
    if record is not None:
        record.finish(result, {**initial, "used": w.budget.used if w.online else len(w.draft),
                               "failure": w.failure}, report.elapsed_ms)
    yield "result", result

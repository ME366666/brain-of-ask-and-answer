"""V1.2: a bounded LangGraph. Only public step summaries leave the graph."""
import asyncio
import re
from dataclasses import dataclass, field
from time import perf_counter

import httpx
from langgraph.graph import END, START, StateGraph

from . import config, deepseek, decisions, generation, planning, retrieval, validation
from .ai.queries import variants
from .ai import tables, leave, travel, dialogue, focus
from .graph import REASONS
from .schemas import AgentReport, Result, SearchIn, Step


@dataclass
class Work:
    request: dict
    online: bool
    budget: deepseek.TokenBudget = field(default_factory=deepseek.TokenBudget)
    text: str = ""
    style: str = "direct"
    intro: str = ""
    tasks: list = field(default_factory=list)
    pending: list = field(default_factory=list)
    found: dict = field(default_factory=dict)
    batches: dict = field(default_factory=dict)
    seen: set = field(default_factory=set)
    evidence: list = field(default_factory=list)
    claims: list = field(default_factory=list)
    rounds: int = 0
    hint: str = ""
    keywords: dict = field(default_factory=dict)
    original: tuple | None = None
    rejected: set = field(default_factory=set)
    reviewed: bool = False
    context: str = ""
    draft: str = ""
    detail: str = ""
    next: str = ""
    answer: str = ""
    outcome: str = ""
    status: str = ""
    failure: str = ""
    corrected: bool = False
    conflict: bool = False
    stay: travel.Stay | None = None
    stay_answer: str = ""
    annual: leave.Request | None = None
    exact: set = field(default_factory=set)

    @property
    def model_led(self):
        # The interactive DeepSeek selector keeps a verified local baseline.
        # Unspecified API mode retains the provider-led planning contract.
        return self.online and not self.request.get("enhance")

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
    intent, question, w.intro = dialogue.split_turn(q["question"])
    if intent in ("brief", "explain") and q.get("guide_topic") == "help":
        w.finish("answered", dialogue.fallback("help_"+intent, "", True), "guide")
        w.detail = "说明助手能力"
        return
    previous = q["previous"]
    if intent in ("hello", "thanks", "help"):
        subject = dialogue.topic(previous)
        again = q.get("after_guide", False)
        reply = dialogue.fallback(intent, subject, again)
        failure = ""
        if w.online:
            try:
                generated = await deepseek.socialize(question, intent, subject, again, w.budget)
                if dialogue.safe_chat(generated, subject):
                    reply = generated
                else:
                    failure = "model_protocol"
            except deepseek.ModelFailure as exc:
                failure = str(exc)
        w.finish("answered", reply, "guide", failure)
        w.detail = "对话引导 · " + ("在线回复未通过检查或不可用，使用本地引导" if failure else
                                 "自然交流，不涉及制度判断" if w.online else "本地引导")
        return
    if intent in ("explain","brief") and not previous:
        return w.finish("refused", "你想核对哪件事？请告诉我具体问题。", "clarify")
    w.text, ambiguous = planning.understand(question, previous)
    if decisions.personal_absence(w.text) and not re.search("假|公干|离职", w.text):
        return w.finish("refused", "你是要办理请假吗？请说明想请事假、年休假还是其他假，我再核对办理流程和审批人。", "clarify")
    if (re.search("离岗|离开公司", w.text) and re.search("签字|批准|审批|谁批", w.text)
            and not re.search("假|出差|外出|公干|离职", w.text)):
        return w.finish("refused", "你是想请假，还是因公外出？请先说明离岗原因，我再核对适用的审批流程。", "clarify")
    if intent in ("explain","brief"):
        w.style = intent
    elif previous and dialogue.clean(w.text) == dialogue.clean(previous):
        w.style = "explain"
    # Keep remote libraries on their own retrieval path. Never read local
    # documents as a fallback for a mapped knowledge base.
    if config.MODE == "local" or (config.MODE == "course" and not
            config.course_hub_id(q["actor"].tenant_id, q["kb_id"])):
        if (config.ENTERPRISE_ID in (q.get("scopes") or (q["kb_id"],))
                and not config.course_hub_id(q["actor"].tenant_id, config.ENTERPRISE_ID)):
            w.stay = travel.parse(previous) if intent in ("brief","explain") else travel.parse(question, previous)
            if w.stay:
                w.text = w.stay.prompt()
                w.tasks = [w.text]
                w.pending = [0]
                return w.move("retrieve", "核对住宿标准 · " + w.text)
        w.annual = leave.parse(w.text, w.text if intent in ("brief","explain") else question)
    if w.model_led and not w.annual and previous and not ambiguous and w.text == question and w.style == "direct":
        w.text, ambiguous = await planning.contextualize(question, previous, w.budget)
        if ambiguous:
            return w.finish("refused", "你指的是上面哪一项？请补充具体的对象或条件。", "clarify")
    if ambiguous:
        return w.clarify()
    if w.annual:
        w.tasks = list(leave.TASKS[:1] if w.annual.statutory_only else leave.TASKS)
    else:
        w.tasks = await planning.planner.ainvoke((w.text, w.model_led, w.budget))
    if not w.tasks:
        return w.clarify()
    w.pending = list(range(len(w.tasks)))
    w.move("retrieve", ("已结合上文 · " if w.text != q["question"] else "") +
           f"{len(w.tasks)} 项检索任务 · " + " / ".join(t[:50] for t in w.tasks))


def queries(w, i):
    task = w.tasks[i]
    if w.rounds == 1:
        return list(dict.fromkeys(variants(task))) if config.MODE in ("local", "course") else [task]
    if i in w.keywords and not w.conflict:
        return [q for q in dict.fromkeys((task, w.keywords[i])) if (i,q) not in w.seen] or [variants(task)[1]]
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


def calculate_stay(w, rows):
    calculated = w.stay.calculate(rows)
    if not calculated:
        return w.finish("refused", REASONS["refused"])
    w.stay_answer, evidence = calculated
    w.batches[0] = (None, evidence)
    w.exact.add(0)
    return w.move("rerank", "已按城市类别、职级匹配住宿标准")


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

    if w.stay:
        return calculate_stay(w, corpora.get(config.ENTERPRISE_ID) or [])
    if w.annual and all(v is not None for v in corpora.values()) and any(corpora.values()):
        rows = [row for group in corpora.values() if group for row in group]
        w.batches = {i: (None, leave.select(rows, i)) for i in w.pending}
        w.exact.update(w.pending)
        return w.move("rerank", "已核对各库的年假条款")
    w.annual = None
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
        if focus.asks_approval(task) and all(v is not None for v in corpora.values()):
            matched = focus.approval_sources(task, [c for rows in corpora.values() for c in rows])
            if matched:
                w.exact.add(i)
                w.batches[i] = None, matched
                continue
        exact, targets = [], []
        for kb, rows in corpora.items():
            selected = tables.lookup(task, rows, kb == config.ENTERPRISE_ID) if rows is not None else None
            if selected is None:
                targets.append(kb)
            else:
                exact.extend(tables.eligible(task, selected) if kb == config.ENTERPRISE_ID else selected)
        if exact and all(corpora[k] is not None for k in targets):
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
        docs = exact + retrieval.fused(hits)
        docs = [c for c in docs if c.kb_id != config.ENTERPRISE_ID or tables.eligible(task, [c])]
        # Local scores are normalized per library. Avoid boosting the first library.
        w.batches[i] = hits, docs
    count = sum(len(docs) for _, docs in w.batches.values())
    w.move("rerank", f"检索资料 · {len(w.batches)} 项 · {count} 个候选片段")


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
        focus.asks_approval(w.tasks[i]) or tables.CODE.search(w.tasks[i]) or re.search("灯|闪|亮|灭|常绿|常红", w.tasks[i])
        for i in w.pending
    )
    enterprise = req["kb_id"] == config.ENTERPRISE_ID
    if (w.annual or course_table or (course_local and enterprise)
            or (config.MODE == "local" and (enterprise or lookup == library.search))):
        rows = await library.rows(actor.tenant_id, req["kb_id"])
    if w.stay:
        return calculate_stay(w, rows)
    for i in w.pending:
        if rows is not None:
            if w.annual:
                selected = leave.select(rows, i)
            else:
                selected = focus.approval_sources(w.tasks[i], rows) or tables.lookup(w.tasks[i], rows, enterprise)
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
            chosen = await asyncio.to_thread(retrieval.local.rerank, w.tasks[i], docs, hits=None if isinstance(hits, list) else hits, online=w.model_led)
        chosen = [c for c in chosen if decisions.source_key(c) not in w.rejected]
        if re.search(r"请假|休假|[事病婚产年丧]假|假条", w.tasks[i]):
            chosen = [c for c in chosen if not (
                re.search(r"退货|换货|返修|退换|退回设备", c.text)
                and not re.search(r"请假|休假|[事病婚产年丧]假|假条", c.text))]
        if chosen and w.online and not w.model_led and i not in w.exact:
            # Reject a different leave policy even if the workflow verbs match.
            requested = set(re.findall("事假|病假|婚假|产假|工伤假|年假", w.tasks[i].replace("年休假","年假")))
            if requested:
                chosen = [c for c in chosen if not decisions.wrong_policy(requested,c.text)]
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
    w.move("assess", f"累计保留 {len(w.evidence)} 个片段 · 覆盖 {len(w.found)}/{len(w.tasks)} 项")


async def assess(w):
    missing = [i for i in range(len(w.tasks)) if i not in w.found]
    w.hint = ""
    if w.conflict or planning.conflicting(w.evidence):
        if w.rounds == 1:
            w.conflict = True
            w.pending = list(range(len(w.tasks)))
            return w.move("retrieve", "发现数值不一致，补查版本与适用范围")
        return w.finish("refused", "资料中的规定存在冲突，尚不能确认适用版本，请核对生效日期。", "conflict")
    if w.model_led and not w.stay and not w.annual and (missing or len(w.tasks)>1 or len(w.evidence)>1) and w.budget.calls < config.MAX_CALLS-2:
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
    w.keywords.clear()
    if w.online and not w.model_led and await decisions.reconsider(w, missing):
        return
    if w.original and missing and (w.rounds >= config.MAX_ROUNDS or not w.batches
                                   or all(i in w.exact for i in missing)):
        # Never publish a partial answer to a model-inferred question.
        unresolved = [w.tasks[i] for i in missing]
        w.tasks, w.found, w.evidence = w.original
        w.original = None
        w.pending = []
        if w.evidence and len(unresolved) < 4:
            w.tasks = w.tasks + unresolved
            w.pending = list(range(1, len(w.tasks)))
        if not w.evidence:
            return w.finish("refused", REASONS["refused"])
        return w.move("generate", "新检索未能完整核实，保留原问题的依据")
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
    if w.model_led and not w.stay and not w.annual:
        if w.budget.calls > config.MAX_CALLS-2:
            raise deepseek.ModelFailure("budget")
        prompt = w.text if not w.pending else "仅回答有证据的问题：" + "；".join(
            t for i,t in enumerate(w.tasks) if i not in w.pending)
        if w.corrected:
            prompt += "（重新严格核对数字、人群和逐字引文，逐项作答。）"
        if w.style == "direct":
            w.claims = await deepseek.draft(prompt, w.evidence, w.budget)
        else:
            w.claims = await deepseek.draft(prompt, w.evidence, w.budget, w.style)
    else:
        w.draft = await generation.chain.ainvoke(w.evidence)
        if len(w.draft) > config.TOTAL_LIMIT:
            raise deepseek.ModelFailure("budget")
    if w.stay:
        return w.move("verify", "已核算实际费用、标准内金额与超出部分")
    if w.annual:
        return w.move("verify", "已提取年假条款，将在本地核对档位和天数")
    w.move("verify", "已生成待核对答复" if not w.corrected else "已依据原文重新生成")


async def verify(w):
    if w.model_led and not w.stay and not w.annual:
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
        answer = w.stay_answer or w.draft
        if not w.annual and not w.stay and not w.pending and len(w.evidence) == len(w.tasks) == 1:
            source = w.evidence[0]
            span = focus.select(w.text, source.text, int(w.style == "explain"))
            if w.style == "explain" and not focus.asks_approval(w.text):
                span = f"依据是《{source.title}》{source.location}：{span or source.text}"
            if span and len(span) + len(answer) + 6 <= config.TOTAL_LIMIT:
                answer = span + " [1]\n\n" + answer
        if w.annual and not w.pending:
            # Only add trusted arithmetic after the exact citations have passed
            # verification. Model output is never allowed to invent a total.
            answer = leave.summary(w.annual, w.evidence) + "\n\n" + answer
            if len(answer) > config.TOTAL_LIMIT:
                raise deepseek.ModelFailure("budget")
    missing_note = ""
    if w.pending:
        missing_note = "\n尚无充分依据的部分：" + "、".join(w.tasks[i] for i in w.pending)
    if not w.model_led and not w.annual and not w.stay and len(w.tasks) > 1:
        lines = []
        for i, task in enumerate(w.tasks):
            if i in w.pending:
                continue
            docs = w.found.get(i, [])
            if len(docs) != 1:
                break
            span = focus.select(task, docs[0].text, int(w.style == "explain"))
            if span and w.style == "explain" and "审批权限" not in docs[0].text:
                span = f"依据是《{docs[0].title}》{docs[0].location}：{span}"
            if not span:
                break
            lines.append(f"{span} [{w.evidence.index(docs[0])+1}]")
        summary = "\n".join(lines) + missing_note
        if lines and len(lines) == len(w.tasks)-len(w.pending) and len(summary)+len(answer)+2 <= config.TOTAL_LIMIT:
            answer = summary + "\n\n" + answer
            missing_note = ""
    # Keep original citations available without repeating unrelated clauses.
    if config.COURSE and not w.model_led and not w.stay and answer.endswith("\n\n" + w.draft):
        answer = answer[:-(len(w.draft)+2)]
    answer += missing_note
    w.finish("answered", answer, "partial" if w.pending else "answered")

    # A computed approval range explains the result better than a paraphrase
    # of a single table row. Keep the verified comparison for these follow-ups.
    if (not w.original and w.style in ("brief", "explain") and not w.pending and len(w.tasks) == len(w.evidence) == 1
            and focus.asks_approval(w.text) and focus.select(w.text, w.evidence[0].text)):
        w.detail = "已按请假天数核对审批范围"
        return
    if not w.original and not w.pending and len(w.tasks) == 1:
        joint = focus.joint_approval(w.text, w.evidence, int(w.style == "explain"))
        if joint:
            links = "".join(f"[{i+1}]" for i in range(len(w.evidence)))
            w.answer = f"{joint} {links}"
            w.detail = "已拼接并核对同一审批表的相邻片段"
            return
    if w.online and not w.model_led and not (w.pending or w.stay or w.annual):
        w.move("enhance", "已核对原文，保留本地答案")


async def enhance(w):
    # Commit the rewrite and its renumbered citations together, only after both checks.
    # Generated search terms are never the question used for the final audit.
    question = w.text
    if w.context:
        question = f"仅用于确定指代的上文：{w.context}。本轮问题：{w.text}"
    candidate = w.evidence
    if w.original:
        _, _, baseline = w.original
        w.evidence = baseline
        w.answer = generation.extract(baseline) if baseline else REASONS["refused"]
        if not baseline:
            w.status = w.outcome = "refused"
        elif len(baseline) == 1:
            span = focus.select(w.text, baseline[0].text, int(w.style == "explain"))
            if span:
                w.answer = span + " [1]" + ("" if config.COURSE else "\n\n" + w.answer)
    # Keep the candidate for online verification, but fail closed on a weak
    # local fallback. A rewritten task must not vouch for its own baseline.
    tasks, found = w.original[:2] if w.original else (w.tasks, w.found)
    if not w.evidence:
        w.move(END, "没有可安全采用的本地答案 · 在线答复未通过核验")
    elif not all(
        (not w.original and i in w.exact) or
        (found.get(i) and all(decisions.relevant(task, c.text) for c in found[i]))
        for i, task in enumerate(tasks)
    ):
        w.finish("refused", REASONS["refused"])
        w.detail = "本地证据与问题关联不足，未采用原文摘录"
    else:
        w.move(END, "已采用本地核对结果 · 在线答复未通过完整性核对")
    try:
        async with asyncio.timeout(18):
            excerpts = [focus.excerpt(t, c.text) for t, c in zip(w.tasks, candidate)]
            if (len(candidate) == len(w.tasks) and all(excerpts)
                    and all(w.found[i] == [doc] for i, doc in enumerate(candidate))):
                claims = await deepseek.polish(question, excerpts, w.budget, w.style)
            elif w.style == "direct":
                claims = await deepseek.draft(question, candidate, w.budget)
            else:
                claims = await deepseek.draft(question, candidate, w.budget, w.style)
            if not generation.grounded(claims, candidate):
                return
            if not generation.covers_tasks(claims, w.tasks, w.found, candidate):
                return
            answer, sources = generation.render(claims, candidate)
            if len(answer) > config.TOTAL_LIMIT or not await deepseek.audit(question, claims, candidate, w.budget):
                return
    except (deepseek.ModelFailure, TimeoutError, OSError, ValueError, httpx.HTTPError) as exc:
        w.failure = str(exc) if isinstance(exc, deepseek.ModelFailure) else "model_unavailable"
        detail = "已采用本地核对结果" if w.evidence else "没有可安全采用的本地答案"
        return w.move(END, detail + " · 在线服务暂不可用")
    w.status = w.outcome = "answered"
    w.answer, w.evidence = answer, sources
    w.move(END, "在线答复已逐项核对原文和引用")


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
                        (assess, ["retrieve", "generate"]), (generate, ["verify"]), (verify, ["generate", "enhance"]), (enhance, [])]:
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
    if w.stay and w.status == "answered":
        report.conditions = w.stay.prompt()
    if w.intro and w.status in ("answered", "refused") and len(w.answer)+len(w.intro)+1 <= config.TOTAL_LIMIT:
        w.answer = w.intro + " " + w.answer
    result = Result(**ids, status=w.status, answer=w.answer, citations=w.evidence,
                    rounds=w.rounds, trace=[s.node for s in steps], agent=report)
    if record is not None:
        record.finish(result, {**initial, "used": w.budget.used if w.online else len(w.draft),
                               "failure": w.failure}, report.elapsed_ms)
    yield "result", result

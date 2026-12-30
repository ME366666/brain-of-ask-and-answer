"""Optional online planning. Model output is a search proposal, never evidence."""
import asyncio
import re
import httpx

from . import planning, config, deepseek


async def propose(w, schema, prompt, data):
    if w.budget.calls >= config.MAX_CALLS - 2:
        return None
    try:
        async with asyncio.timeout(7):
            return await planning.decide(schema, prompt, data, w.budget)
    except (deepseek.ModelFailure, OSError, ValueError, httpx.HTTPError):
        return None


def personal_absence(text):
    """Personal absence implies a leave question, not a particular leave type."""
    return (bool(re.search(r"回老家|回趟家|家里.{0,6}(?:事|急)|私事|个人原因", text))
            and bool(re.search(r"签字|谁批|审批|找谁|走.{0,4}流程", text))
            and bool(re.search(r"离岗|离开|休|[一二两三四五六七八九十\d]+[天日]", text))
            and not re.search(r"设备|退货|换货|返修|出差|报销|快递|订单", text))


def source_key(c):
    return (c.kb_id, c.doc_id, c.chunk_id)


def relevant(task, text):
    """Require topic support beyond shared workflow verbs before falling back."""
    def terms(value):
        value = value.lower().replace("年休假", "年假")
        for pattern, label in (
            (r"年假|婚假|病假|事假|请.{0,5}天假|假条|请假|休假|假期|审批权限", "请假"),
            (r"补签|打卡|补卡", "打卡"),
            (r"薪资|薪酬|工资", "工资"),
            (r"差旅|出差", "出差"),
            (r"结婚|婚假", "婚假"),
            (r"住宿|酒店", "住宿"),
        ):
            value = re.sub(pattern, label, value)
        value = re.sub(r"请问|怎么|如何|什么|哪些|需要|应该|多少|几天|申请|流程|办理|提交|"
                       r"审批|批准|签字|找谁|处理|规定|公司|员工|可以|情况|这个|进行|要求|"
                       r"[一二三四五六七八九十两\d]+天", " ", value)
        return set(re.findall(r"(?=([\u4e00-\u9fff]{2}))", value)) | set(
            re.findall(r"[a-z]+[-_]?\d+|[a-z]{3,}", value))
    return bool(terms(task) & terms(text))


def needs_plan(w):
    # Exact matches (e.g. device codes) may cover just one part of a sentence.
    compound = re.search(r"还想|顺便|另外|同时|分别|以及|除了|还有|也想|并且|然后|再帮|也要", w.text)
    if w.exact and not compound:
        return False
    implicit = re.search(r"一起|能不能|怎么办|是不是|的话|签字|找谁|哪种|可不可以|^那|^这种|^这个", w.text)
    return (w.rounds == 1 and len(w.tasks) == 1
            and bool(compound or implicit or not w.evidence or len(w.text) > 26))


def wrong_policy(requested, text):
    named = set(re.findall("事假|病假|婚假|产假|工伤假|年假", text.replace("年休假","年假")))
    return bool(named and named.isdisjoint(requested) and "所有假期" not in text)


def lookup_text(text):
    # Normalize a time question to the wording used by application deadlines.
    # Preserve the applicant, product codes and any stated constraints.
    if re.search("年休?假", text) and "提前" not in text:
        text = re.sub(r"(?:应该|应|该|需要)?(?:在)?(?:什么时候|何时|哪天)(?:提出|提交|提)(?:申请)?",
                      "提前几天申请", text)
    return text


async def reconsider(w, missing):
    """Use the first local pass as a baseline; only retry inside the same scopes."""
    if w.rounds >= config.MAX_ROUNDS or w.annual or w.stay or not w.batches:
        return False
    if needs_plan(w):
        previous = w.request.get("previous","")[:300]
        choice = await propose(w, planning.Decision, planning.DECISION,
                               {"current": w.text, "previous": previous,
                                "evidence": [c.text[:350] for c in w.evidence[:3]]})
        # A rejected baseline must not return through either retry or fallback.
        veto = bool(choice and choice.unrelated and w.evidence and not w.exact)
        if veto:
            w.rejected.update(source_key(c) for c in w.evidence)
            w.found.clear()
            w.evidence.clear()
            missing[:] = [0]
        if not choice or not planning.valid_plan(choice,w.text,previous):
            return False
        if choice.intent == "clarify":
            if not w.evidence or (not w.exact and not any(
                    relevant(w.text, c.text) for c in w.evidence)):
                w.finish("refused", planning.QUESTIONS[choice.needs], "clarify")
                return True
            return False
        tasks = [lookup_text(t.question.strip()) for t in choice.tasks]
        if w.style == "direct":
            w.style = choice.style
        if tasks == w.tasks and not missing:
            return False
        # Preserve a verified single-task retrieval in case the new reading fails.
        w.original = (w.tasks, w.found, w.evidence)
        w.context = previous if choice.intent == "followup" else ""
        w.tasks, w.found, w.evidence = tasks, {}, []
        w.exact.clear()
        w.pending = list(range(len(tasks)))
        w.keywords = {i:t.keywords.strip() for i,t in enumerate(choice.tasks)}
        w.move("retrieve", ("排除无关证据，" if veto else "") + f"结合语境重新检索 · {len(tasks)} 项 · " +
               " / ".join(t[:40] for t in tasks))
        return True

    # Review remaining gaps only. A reviewer cannot discard known answers or
    # turn a missing passage into a supported conclusion.
    gaps = [i for i in missing if i not in w.exact]
    if not gaps or w.reviewed:
        return False
    w.reviewed = True
    review = await propose(w, planning.Review, planning.REVIEW, {
        "question":w.text, "tasks":w.tasks, "round":w.rounds,
        "missing":[i+1 for i in gaps],
        "evidence":{str(i+1):[c.text[:350] for c in docs[:2]] for i,docs in w.found.items()}
    })
    if not review:
        return False
    if review.action == "clarify" and not w.evidence and not w.original:
        w.clarify()
        return True
    if review.action == "stop" and w.original and not w.original[2] and not w.evidence:
        # End an unproductive speculative search without accepting any claims.
        w.finish("refused", "补查后仍没有可核对的原文，请补充制度名称或具体适用条件。")
        return True
    if review.action == "search" and review.query.strip() and review.missing:
        i = review.missing[0]-1
        if (i in gaps and planning.anchors(review.query) <= planning.anchors(w.tasks[i])
                and not re.search(r"https?://|[<>\[\]{}]", review.query)):
            w.pending = gaps
            w.keywords = {i:review.query.strip()}
            w.move("retrieve", f"按证据缺口补查第 {i+1} 项")
            return True
    return False

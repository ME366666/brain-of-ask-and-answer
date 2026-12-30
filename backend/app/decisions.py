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
                               {"current": w.text, "previous": previous})
        if not choice or not planning.valid_plan(choice,w.text,previous):
            return False
        if choice.intent == "clarify":
            if not w.evidence:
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
        w.move("retrieve", f"结合语境重新检索 · {len(tasks)} 项 · " +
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

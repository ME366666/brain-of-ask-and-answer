"""A 负责的生成适配器。模型只给出证据位置，最终引用及其编号由服务器构造。"""
import re
from langchain_core.runnables import RunnableLambda
from . import deepseek
from .schemas import Chunk
from .validation import consistent


def extract(evidence: list[Chunk]) -> str:
    return "\n".join(f"{chunk.text} [{i}]" for i, chunk in enumerate(evidence, 1))


chain = RunnableLambda(extract)


def grounded(claims: list[deepseek.Claim], evidence: list[Chunk]) -> bool:
    if not claims:
        return False
    for claim in claims:
        if not 1 <= claim.source <= len(evidence):
            return False
        text = evidence[claim.source-1].text
        if not claim.quote.strip() or claim.quote not in text or not claim.answer.strip():
            return False
        if re.search(r"[\[\]【】<>]", claim.answer):
            return False
        numbers = lambda s: set(re.findall(r"\d+(?:\.\d+)?%?", s))
        if not consistent(claim.answer, claim.quote) or not numbers(claim.answer) <= numbers(claim.quote):
            return False
    return True


def render(claims: list[deepseek.Claim], evidence: list[Chunk]) -> tuple[str, list[Chunk]]:
    indices, lines = {}, []
    for claim in claims:
        index = indices.setdefault(claim.source, len(indices)+1)
        lines.append(f"{claim.answer.strip()} [{index}]")
    return "\n".join(lines), [evidence[i-1] for i in indices]


def covers_tasks(claims, tasks, found, evidence):
    """Check each task against its own sources, before citation renumbering."""
    from .ai import focus
    from .ai.quantities import normalize

    # An approval table names a reviewer. It cannot prove an actual decision.
    for claim in claims:
        answer = normalize(claim.answer)
        if re.search(r"已(?:经)?(?:获批|批准|通过审批|审批通过|同意|为你提交)|保证(?:获批|通过)|一定(?:会)?(?:获批|批准|通过)", answer):
            return False
        if re.search(r"无需审批|不用审批|免审批|直接休假|不用请假", answer) and not re.search(
                r"无需审批|不用审批|免审批|直接休假|不用请假", normalize(claim.quote)):
            return False
    if len(claims) < len(tasks):
        return False
    for i, task in enumerate(tasks):
        docs = found.get(i, [])
        relevant = [c for c in claims if evidence[c.source-1] in docs]
        if not relevant:
            return False
        if len(docs) == 1:
            span = focus.select(task, docs[0].text)
            answer = normalize("".join(c.answer for c in relevant))
            role = re.search(r"由(.+?)审批", span)
            if role and role[1] not in answer:
                return False
            if not role:
                units = r"\d+(?:\.\d+)?(?:个?工作日|天|小时|分钟|元|%)"
                if not set(re.findall(units, normalize(span))) <= set(re.findall(units, answer)):
                    return False
    return True

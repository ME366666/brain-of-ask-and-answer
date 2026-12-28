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

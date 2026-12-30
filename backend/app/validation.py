"""Conservative checks before the semantic reviewer sees a generated claim."""
import re
from .schemas import Chunk


def supported(draft: str, evidence: list[Chunk]) -> bool:
    expected = "\n".join(f"{item.text} [{i}]" for i, item in enumerate(evidence, 1))
    return bool(evidence and draft) and draft == expected


def consistent(answer: str, quote: str) -> bool:
    """Reject obvious changes to quantities, obligations, roles or approval order."""
    for pattern in (r"[零〇一二三四五六七八九十百千万两\d]+(?:\.\d+)?\s*(?:个工作日|工作日|天|小时|个月|次|万元|元|晚|周岁|年|%)",
                    r"试用期员工|正式员工|部门负责人|总经理|直属主管|人事经理|分管副总|人力资源部"):
        if not set(re.findall(pattern, answer.replace(" ", ""))) <= set(re.findall(pattern, quote.replace(" ", ""))):
            return False
    for negative, positive in (("不得|禁止|不允许|不可", "可以|允许|可申请"),
                               ("无需|不必|不用", "必须|需要|须提前")):
        if bool(re.search(negative, quote)) != bool(re.search(negative, answer)):
            if re.search(positive, answer + quote):
                return False
    sequence = re.findall(r"提交|审批|备案", answer)
    positions = [quote.find(word) for word in sequence]
    return len(sequence) < 2 or (min(positions) >= 0 and positions == sorted(positions))

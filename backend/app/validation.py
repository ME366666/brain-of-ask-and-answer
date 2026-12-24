"""C 负责校验。首版严格比较每段引文，接入生成模型时替换为逐结论核验。"""
from .schemas import Chunk

def supported(draft: str, evidence: list[Chunk]) -> bool:
    expected = "\n".join(f"{item.text} [{i}]" for i, item in enumerate(evidence, 1))
    return bool(evidence and draft) and draft == expected

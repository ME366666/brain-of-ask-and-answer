"""A 的生成扩展点。默认只摘录原文，无需 API Key。"""
from langchain_core.runnables import RunnableLambda
from .schemas import Chunk

def extract(evidence: list[Chunk]) -> str:
    return "\n".join(f"{chunk.text} [{i}]" for i, chunk in enumerate(evidence, 1))

chain = RunnableLambda(extract)

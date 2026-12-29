"""课程模型的固定服务地址。在线请求需要管理员显式启用。"""
import httpx

from .. import config
from .evidence import select


async def rerank(question, docs):
    if not docs:
        return []
    # Limit online candidate volume, retaining the order from RRF.
    batch = docs[:10]
    async with httpx.AsyncClient(timeout=config.MODEL_TIMEOUT, trust_env=False) as client:
        response = await client.post(
            config.DASH_URL + "/api/v1/services/rerank/text-rerank/text-rerank",
            headers={"Authorization": "Bearer " + config.EMBED_KEY},
            json={"model": "gte-rerank-v2", "input": {"query": question,
                  "documents": [d.text for d in batch]},
                  "parameters": {"top_n": len(batch), "return_documents": False}})
        response.raise_for_status()
    try:
        order = [r["index"] for r in response.json()["output"]["results"]]
        if any(type(i) is not int for i in order) or sorted(order) != list(range(len(batch))):
            raise ValueError("Invalid rerank order")
    except (KeyError, TypeError) as exc:
        raise ValueError("Invalid rerank payload") from exc
    return select(question, [batch[i] for i in order], 2)

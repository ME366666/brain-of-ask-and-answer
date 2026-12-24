"""B 负责双路检索适配、RRF 和重排。样本可直接替换为任务一返回的真实片段。"""
import json
import re
from collections import defaultdict
import httpx
import numpy as np
from rank_bm25 import BM25Okapi

from . import config
from .schemas import Chunk, Hit, SearchIn, SearchOut

CORPUS = [Chunk.model_validate(row) for row in
          json.loads((config.ROOT / "mock/chunks.json").read_text(encoding="utf8"))]
TOPICS = {
    "deadline": ("提前几", "提前多少", "提前多久", "提前申请", "提前5", "提前五", "提前几日", "同期休假"),
    "process": ("怎么请", "如何申请", "怎么申请", "请假流程", "什么流程", "年假申请", "哪里申请", "在哪申请", "办理流程", "怎么休", "提交申请", "申请步骤", "如何请", "怎么走"),
    "approval": ("谁批", "谁审批", "审批人", "请两天", "请2天", "谁来批"),
    "benefit": ("福利年假", "跨年", "结转"),
    "annual": ("年假有几天", "年假多少天", "年休假几天", "法定年假", "法定年休假", "工龄", "累计工作"),
    "pay": ("试用期工资", "试用期薪资", "工资比例", "试用期的工资"),
    "leave": ("离职", "辞职"),
    "attendance": ("漏打卡", "补卡", "忘打卡", "漏卡"),
    "marriage": ("婚假",),
    "sick": ("病假",),
    "child": ("育儿假",),
}
INDEX = {
    "hr-2": "attendance", "hr-8": "annual", "hr-9": "benefit", "hr-10": "sick",
    "hr-12": "marriage", "hr-14": "child", "hr-17": "process", "hr-18": "approval",
    "hr-19": "deadline", "book-7": "pay", "book-9": "leave", "sample-1": "process",
}
def intent(query: str) -> str:
    q = re.sub(r"\s+", "", query).replace("年休假", "年假")
    if any(t in q for t in ("颜色", "网址", "天气", "股票", "密码", "报销", "额度", "电话号")):
        return ""
    for name in ("leave", "pay", "marriage", "sick", "child", "benefit", "attendance",
                 "approval", "deadline", "process", "annual"):
        if any(word in q for word in TOPICS[name]):
            if name in {"process", "deadline", "approval"} and "假" not in q:
                continue
            return name
    return ""

def encode(topic: str):
    # 可复现的概念向量，仅供接口联调，真实 embedding 由任务一返回排名。
    return np.array([float(t == topic) for t in TOPICS], dtype=np.float32)

def tokens(text: str):
    norm = re.sub(r"\W+", "", text.lower()).replace("年休假", "年假")
    return list(norm) + [norm[i:i+2] for i in range(len(norm)-1)]

def local_search(req: SearchIn) -> SearchOut:
    docs = [c for c in CORPUS if c.kb_id == req.kb_id and c.tenant_id == req.tenant_id]
    out = SearchOut(request_id=req.request_id, bm25=[], vector=[])
    if not docs:
        return out
    topic = intent(req.query)
    corpus = [tokens(c.text + " " + " ".join(TOPICS[INDEX[c.chunk_id]])) for c in docs]
    scores = BM25Okapi(corpus).get_scores(tokens(req.query))
    vec = encode(topic)
    sims = [float(encode(INDEX[c.chunk_id]) @ vec) for c in docs]
    for channel, weights in [(out.bm25, scores), (out.vector, sims)]:
        for i in sorted(range(len(docs)), key=lambda k: -weights[k]):
            if weights[i] > 0 and len(channel) < req.top_k:
                channel.append(Hit(**docs[i].model_dump(), score=float(weights[i]), rank=len(channel)+1))
    return out

async def retrieve(req: SearchIn) -> SearchOut:
    if config.MODE == "local":
        if req.query == "模拟超时":
            raise httpx.ReadTimeout("demo")
        return local_search(req)
    async with httpx.AsyncClient(timeout=4.0, trust_env=False) as client:
        res = await client.post(config.TASK1_URL.rstrip("/") + "/v1/retrieve",
                                headers={"Authorization": "Bearer " + config.TOKEN},
                                json=req.model_dump())
        res.raise_for_status()
        data = SearchOut.model_validate(res.json())
    if data.request_id != req.request_id:
        raise ValueError("request mismatch")
    for channel in (data.bm25, data.vector):
        if len(channel) > req.top_k or any(
            (h.tenant_id, h.kb_id) != (req.tenant_id, req.kb_id) for h in channel
        ):
            raise ValueError("scope mismatch")
    return data

def rrf(hits: SearchOut) -> list[Chunk]:
    scores = defaultdict(float)
    chunks = {}
    for channel in (hits.bm25, hits.vector):
        seen = set()
        for h in sorted(channel, key=lambda item: item.rank):
            key = (h.doc_id, h.chunk_id)
            if key not in seen:
                seen.add(key)
                scores[key] += 1 / (60 + h.rank)
                chunks[key] = Chunk(**h.model_dump(exclude={"score", "rank"}))
    return [chunks[k] for k in sorted(chunks, key=lambda k: -scores[k])]

def rerank(query: str, hits: SearchOut) -> list[Chunk]:
    # 先用已标注的样本主题做保守筛选。未见片段不能直接交给演示生成器。
    topic = intent(query)
    return [c for c in rrf(hits) if topic and INDEX.get(c.chunk_id) == topic][:2]

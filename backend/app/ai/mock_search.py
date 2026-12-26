"""固定样本模拟器。禁止用于真实文档。"""
import json
import re
import numpy as np
from rank_bm25 import BM25Okapi

from .. import config
from ..schemas import Chunk, Hit, SearchIn, SearchOut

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

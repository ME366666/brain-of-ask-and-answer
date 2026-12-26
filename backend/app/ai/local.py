"""小语料离线基线。按授权范围临时建索引，供 B 换成持久化双路索引。"""
from collections import Counter
import math
import re

from pydantic import TypeAdapter
from rank_bm25 import BM25Plus

from .. import config
from ..schemas import Chunk, Hit, SearchIn, SearchOut
from .mock_search import CORPUS


def parse(raw: bytes) -> list[Chunk]:
    rows = TypeAdapter(list[Chunk]).validate_json(raw)
    ids = {(c.tenant_id, c.kb_id, c.doc_id, c.chunk_id) for c in rows}
    if not rows or len(ids) != len(rows):
        raise ValueError("Empty corpus or duplicate chunk key")
    return rows


def corpus() -> list[Chunk]:
    try:
        return parse(config.LOCAL_CORPUS.read_bytes())
    except FileNotFoundError:
        return CORPUS


def normalize(text: str) -> str:
    text = re.sub(r"\s+", "", text.casefold()).replace("年休假", "年假")
    text = re.sub("怎么请|如何请|流程|办理步骤", "提交申请", text)
    text = re.sub("谁批|谁来批", "审批", text)
    return text.replace("薪资", "工资").replace("辞职", "离职")


def terms(text: str) -> list[str]:
    words = []
    for part in re.findall(r"[a-z0-9]+(?:[-_.][a-z0-9]+)*|[\u3400-\u9fff]+", normalize(text)):
        if part.isascii() or len(part) == 1:
            words.append(part)
        else:
            words.extend(part[i:i+2] for i in range(len(part)-1))
    return words


def cosine(a, b, idf):
    def norm(freq):
        return math.sqrt(sum((v * idf[k])**2 for k, v in freq.items()))
    return sum(a[k]*b[k]*idf[k]**2 for k in a.keys() & b.keys()) / (norm(a)*norm(b) or 1)


def search(req: SearchIn, rows: list[Chunk]) -> SearchOut:
    out = SearchOut(request_id=req.request_id, bm25=[], vector=[])
    docs = [c for c in rows if (c.tenant_id, c.kb_id) == (req.tenant_id, req.kb_id)]
    query = Counter(terms(req.query))
    texts = [terms(c.title + "。" + c.text) for c in docs]
    if not query or not any(texts):
        return out
    # delta=0 避免零命中也得到正分。Plus 的 IDF 在单条样本库也能工作。
    scores = BM25Plus(texts, delta=0).get_scores(list(query))
    df = Counter(t for text in texts for t in set(text))
    idf = {k: 1 + math.log((len(docs)+1)/(df[k]+1)) for k in df.keys() | query.keys()}
    sims = [cosine(query, Counter(text), idf) for text in texts]
    for channel, weights in [(out.bm25, scores), (out.vector, sims)]:
        order = sorted(range(len(docs)), key=lambda k: -weights[k])
        for i in order[:req.top_k]:
            if weights[i] > 0:
                channel.append(Hit(**docs[i].model_dump(), score=float(weights[i]), rank=len(channel)+1))
    return out


def rerank(question: str, candidates: list[Chunk]) -> list[Chunk]:
    """按正文覆盖度重排，同分沿用 RRF。离线摘录只取最佳原文。"""
    q = normalize(question)
    keys = set(terms(q))
    if not keys:
        return []
    # 缺少问题中明确限定的字段时，禁止用同主题的其他条款代答。
    required = {w for w in ("提前", "颜色", "网址", "电话号", "密码", "报销", "额度",
                            "婚假", "病假", "育儿假", "离职", "工资", "审批", "补卡",
                            "跨年", "福利", "法定", "假", "年假") if w in q}
    required.update(re.findall(r"[a-z]+[-_.]\d[\w.-]*\b", q, flags=re.ASCII))
    ranked = []
    for c in candidates:
        body = normalize(c.title + "。" + c.text)
        if any(w not in body for w in required if w != "年假"):
            continue
        if "年假" in q and "年假" not in body and "所有假期" not in body:
            continue
        overlap = keys.intersection(terms(c.text))
        if not overlap and any(k in c.title.casefold() for k in required if k.isascii()):
            overlap = keys.intersection(terms(c.title))
        if not overlap or (len(overlap) == 1 and len(keys) > 4 and not required):
            continue
        heading = c.text.partition("\n")[0]
        bonus = len(keys.intersection(terms(heading))) if len(heading) <= 16 else 0
        ranked.append((len(overlap) + bonus, c))
    ranked.sort(key=lambda item: -item[0])
    if not ranked:
        return []
    limit = 2 if config.GENERATION == "deepseek" else 1
    return [c for _, c in ranked[:limit]]

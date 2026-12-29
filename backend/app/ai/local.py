"""小语料离线基线。按授权范围和文档内容复用双路索引。"""
from collections import Counter
from functools import lru_cache
import logging
import math
import re

from pydantic import TypeAdapter
from rank_bm25 import BM25Plus

from .. import config
from ..schemas import Chunk, Hit, SearchIn, SearchOut
from .mock_search import CORPUS
from .queries import scenario
from .evidence import select


def parse(raw: bytes) -> list[Chunk]:
    rows = TypeAdapter(list[Chunk]).validate_json(raw)
    ids = {(c.tenant_id, c.kb_id, c.doc_id, c.chunk_id) for c in rows}
    if not rows or len(ids) != len(rows):
        raise ValueError("Empty corpus or duplicate chunk key")
    return rows


@lru_cache(maxsize=1)
def enterprise():
    data = parse((config.ROOT / "knowledge/enterprise.json").read_bytes())
    if any((c.tenant_id, c.kb_id) != ("demo", "enterprise") for c in data):
        raise ValueError("Invalid enterprise scope")
    return data


def corpus() -> list[Chunk]:
    try:
        rows = parse(config.LOCAL_CORPUS.read_bytes())
    except FileNotFoundError:
        rows = CORPUS
    if any(c.tenant_id == "demo" and c.kb_id == "enterprise" for c in rows):
        return rows
    return rows + enterprise()


def normalize(text: str) -> str:
    text = re.sub(r"\s+", "", text.casefold()).replace("年休假", "年假")
    text = re.sub("怎么请|如何请|流程|办理步骤", "提交申请", text)
    text = re.sub("谁批|谁来批", "审批", text)
    text = re.sub("薪资|薪酬|薪水", "工资", text)
    text = re.sub("没转正|未转正", "试用期", text)
    text = re.sub("漏签|忘了?打卡", "漏打卡", text)
    return text.replace("辞职", "离职").replace("生病请假", "病假").replace("补签", "补卡")


def terms(text: str) -> list[str]:
    words = []
    for part in re.findall(r"[a-z0-9]+(?:[-_.][a-z0-9]+)*|[\u3400-\u9fff]+", normalize(text)):
        if part.isascii() or len(part) == 1:
            words.append(part)
        else:
            words.extend(part[i:i+2] for i in range(len(part)-1))
    return words


@lru_cache(maxsize=1)
def segmenter():
    import jieba
    jieba.setLogLevel(logging.ERROR)
    return jieba.Tokenizer()


def lexical(text):
    tokens = terms(text)
    if config.COURSE or config.RETRIEVAL_ENGINE == "bge":
        tokens += [t for t in segmenter().cut_for_search(normalize(text), HMM=False)
                   if len(t) >= 2 and not t.isascii()]
    return tokens


@lru_cache(maxsize=8)
def build_index(tenant: str, kb: str, documents: tuple[tuple[str, str], ...], engine: str):
    """以有序标题和正文作缓存键。编号和位置始终从当前语料读取。"""
    texts = [lexical(title + "。" + text) for title, text in documents]
    if not any(texts):
        return None
    bm25 = BM25Plus(texts, delta=0)
    if engine == "bge":
        return bm25, None, None
    df = Counter(t for text in texts for t in set(text))
    idf = {k: 1 + math.log((len(texts)+1)/(v+1)) for k, v in df.items()}
    vectors = [unit_vector(text, idf, len(texts)) for text in texts]
    return bm25, idf, vectors


def unit_vector(tokens, idf, size):
    unseen = 1 + math.log(size + 1)
    weights = {k: v * idf.get(k, unseen) for k, v in Counter(tokens).items()}
    length = math.sqrt(sum(v*v for v in weights.values())) or 1
    return {k: v / length for k, v in weights.items()}


def search(req: SearchIn, rows: list[Chunk], *, hypothesis=None) -> SearchOut:
    out = SearchOut(request_id=req.request_id, bm25=[], vector=[])
    docs = [c for c in rows if (c.tenant_id, c.kb_id) == (req.tenant_id, req.kb_id)]
    query = lexical(req.query)
    if not query or not docs:
        return out
    index = build_index(req.tenant_id, req.kb_id, tuple((c.title, c.text) for c in docs), config.RETRIEVAL_ENGINE)
    if index is None:
        return out
    bm25, idf, vectors = index
    scores = bm25.get_scores(list(dict.fromkeys(query)))
    if config.RETRIEVAL_ENGINE == "bge":
        from . import vector_store
        sims = vector_store.scores(req, docs, hypothesis=hypothesis)
        # 稠密余弦通常不为零，过滤低相关候选后再融合。
        sims = [score if score >= 0.36 else 0 for score in sims]
    else:
        expanded = query + terms(scenario(req.query))
        vector = unit_vector(expanded, idf, len(docs))
        sims = [sum(w * doc.get(t, 0) for t, w in vector.items()) for doc in vectors]
    for channel, weights in [(out.bm25, scores), (out.vector, sims)]:
        order = sorted(range(len(docs)), key=lambda k: -weights[k])
        for i in order[:req.top_k]:
            if weights[i] > 0:
                channel.append(Hit(**docs[i].model_dump(), score=float(weights[i]), rank=len(channel)+1))
    return out


def corroborated(hits: SearchOut | None):
    """只使用本地归一化 BGE 的可比余弦分数。外部服务分数没有同样的定义。"""
    if hits is None or (config.MODE != "local" and not config.BGE_COURSE) or not hits.vector:
        return None
    first = hits.vector[0]
    runner_up = hits.vector[1].score if len(hits.vector) > 1 else 0.36
    key = first.doc_id, first.chunk_id
    agrees = hits.bm25 and (hits.bm25[0].doc_id, hits.bm25[0].chunk_id) == key
    if first.score - runner_up >= 0.08 and first.score >= (0.56 if agrees else 0.64):
        return key, (-1.5 if agrees and first.score - runner_up >= 0.15 else -0.45)
    return None


def rank_candidates(question: str, candidates: list[Chunk], *, hits: SearchOut | None = None) -> list[Chunk]:
    """按正文覆盖度重排，同分沿用 RRF。离线摘录只取最佳原文。"""
    q = normalize(question)
    # 只对明确询问休假时长的口语表达补充假种，不改变原始问题和引用。
    duration = re.search(r"休(?:息|假)?(?:几|多少)(?:天|日)", q)
    if duration and not re.search("婚假|年假|育儿假|病假|产假|丧假|调休", q):
        if re.search("结婚|领证", q):
            q += "婚假"
        elif re.search("孩子|小孩|子女", q) and re.search("父母|家长|夫妻", q):
            q += "育儿假"
    keys = set(terms(q))
    process = ("年假" in q and re.search("年假申请|申请年假|提交申请|想休|想请|怎么休|如何休", q)
               and not re.search("提前|审批|几天|多少天|资格|能否|可以吗", q))
    if process:
        keys.update(terms("提交申请"))
    if not keys:
        return []
    # 缺少问题中明确限定的字段时，禁止用同主题的其他条款代答。
    required = {w for w in ("提前", "颜色", "网址", "电话号", "密码", "报销", "额度",
                            "婚假", "病假", "育儿假", "离职", "工资", "审批", "补卡",
                            "跨年", "福利", "法定", "假", "年假", "陪产假", "丧假", "产假",
                            "生日", "餐补", "住宿", "带薪", "购物券", "奖金", "津贴") if w in q}
    required.update(re.findall(r"[a-z]+[-_.]\d[\w.-]*\b", q, flags=re.ASCII))
    semantic = config.RETRIEVAL_ENGINE == "bge"
    ranked = []
    for c in candidates:
        body = normalize(c.title + "。" + c.text)
        if any(w not in body for w in required if w != "年假"):
            continue
        if "年假" in q and "年假" not in body and "所有假期" not in body:
            continue
        if re.search("几点|营业时间|开放时间|开门时间", q) and not re.search(
                r"(?:[0-9一二三四五六七八九十两]+(?:点|时整)|[0-9]{1,2}[:：][0-9]{2}|全天|闭馆|不开放|休息日)", body):
            continue
        if "工龄" in q and not re.search("工龄|工作年限|累计工作", body):
            continue
        if re.search("分几次|分次|分开休", q) and not re.search("分次|分段|分开|一次性", body):
            continue
        if duration and "育儿假" in q:
            age = re.search(r"([0-9]+|[一二两三四五六七八九])周?岁", q)
            if age:
                digits = str.maketrans("一二两三四五六七八九", "1223456789")
                if not re.search(r"(?<![0-9])" + age[1].translate(digits) + r"周?岁", body.translate(digits)):
                    continue
        if duration and not re.search(r"(?:[0-9一二三四五六七八九十两]+|半)(?:个工作|工作)?[天日]", normalize(c.text)):
            continue
        overlap = keys.intersection(terms(c.text))
        if not overlap and any(k in c.title.casefold() for k in required if k.isascii()):
            overlap = keys.intersection(terms(c.title))
        weak = not overlap or (len(overlap) == 1 and len(keys) > 4 and not required)
        if weak and not semantic:
            continue
        heading = c.text.partition("\n")[0]
        bonus = len(keys.intersection(terms(heading))) if len(heading) <= 16 else 0
        # 适用人群只在业务内容相符时优先，避免用试用期工资回答试用期请假。
        if process and "申请" not in body and "办理" not in body:
            continue
        if process and re.search("提交申请|申请步骤|申请分|办理渠道|申请入口", body):
            bonus += 3
        specific = "试用期" in q and "试用期" in body
        ranked.append(((specific, len(overlap) + bonus, weak), c))
    if not ranked:
        return []
    if semantic:
        from . import neural
        logits = neural.rerank(question, [c for _, c in ranked])
        # 仅对有独立召回信号的首位放宽弱重合门槛，明确条件始终先过滤。
        supported = corroborated(hits)
        def threshold(c, weak):
            if not weak:
                return -3.5
            return supported[1] if supported and (c.doc_id, c.chunk_id) == supported[0] else 1.0

        ranked = [((specific, score + 3 * math.tanh(float(logit) / 4)), c)
                  for ((specific, score, weak), c), logit in zip(ranked, logits)
                  if logit >= threshold(c, weak)]
    ranked.sort(key=lambda item: item[0], reverse=True)
    return [c for _, c in ranked]


def rerank(question: str, candidates: list[Chunk], *, hits: SearchOut | None = None, rerank_enabled=True, online=None) -> list[Chunk]:
    ranked = rank_candidates(question, candidates, hits=hits) if rerank_enabled else candidates
    if online is None:
        online = ranked and config.online_for(ranked[0].kb_id)
    limit = 2 if online else 1
    if hits is not None and config.RETRIEVAL_ENGINE == "bge" and config.MODE == "local":
        from . import semantic_gate, relevance, sufficiency
        if semantic_gate.enabled():
            def keys(channel):
                return [(c.doc_id, c.chunk_id) for c in channel]
            gate = relevance if config.EVIDENCE_CALIBRATION else semantic_gate
            if config.ANSWERABILITY_REVIEW:
                from . import answerability
                gate = answerability
            elif config.EVIDENCE_SUFFICIENCY:
                gate = sufficiency
            return gate.decide(question, ranked, limit, keys(hits.bm25), keys(hits.vector))[0]
    return select(question, ranked, limit)

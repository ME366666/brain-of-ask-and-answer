"""根据阅读器输出及证据对齐信息预测文段能否支持回答。"""
from dataclasses import dataclass
import logging
import json
from functools import lru_cache
from pathlib import Path
import math
import re

import numpy as np

from . import evidence, reader, sufficiency, relevance

PARAMETERS = Path(__file__).with_name("answerability.json")


@lru_cache(maxsize=1)
def load_weights():
    weights = json.loads(PARAMETERS.read_text(encoding="utf8"))
    if (weights["reader"] != reader.REV
            or any(len(weights[k]) != 14 or not np.isfinite(weights[k]).all()
                   for k in ("coef", "mean", "scale"))
            or min(weights["scale"]) <= 0 or not math.isfinite(weights["bias"])
            or not 0 <= weights["cutoff"] <= 1):
        raise ValueError("Incompatible answerability weights")
    return weights


def clean(text):
    return re.sub(r"[\W_]+", "", evidence.compact(text))


def features(question, passage, reading, ranks):
    q, text = clean(question), clean(passage)
    start, end = reading.start, reading.end
    found = 0 <= start < end <= len(passage)
    answer = clean(passage[start:end]) if found else ""
    local = clean(passage[max(0,start-60):end+60]) if found else ""
    def coverage(n, context):
        parts = {q[i:i+n] for i in range(len(q)-n+1)}
        return sum(p in context for p in parts)/max(len(parts),1)

    return np.array([
        reading.margin, reading.confidence, reading.gap, math.log1p(reading.length),
        float(bool(answer) and answer in q), float(found),
        coverage(1,text), coverage(2,text), coverage(3,text),
        coverage(2,local), coverage(2,text[:60]), coverage(2,text[:15]),
        sum(1/r for r in ranks if r)/2, math.log1p(len(q)),
    ], dtype=float)


def probability(row, weights):
    z = float(np.dot((row-weights["mean"])/weights["scale"],weights["coef"]) + weights["bias"])
    return 1/(1+math.exp(-max(-50,min(z,50))))


@dataclass(frozen=True)
class Audit:
    reason: str
    probability: float | None = None
    span: reader.Reading | None = None


def reading_question(question):
    """只补全无附加条件的申请短语，原始检索、引用和实体检查保持不变。"""
    phrase = re.fullmatch(
        r"(年休?假|婚假|病假|产假|陪产假|育儿假|丧假|调休|加班|报销|补卡|培训)申请[？?]?",
        question.strip(),
    )
    if phrase:
        return f"如何申请{phrase[1]}？"
    return question


def assess(question, doc, bm25, vector, weights):
    key = (doc.doc_id, doc.chunk_id)
    positions = [stream.index(key)+1 if key in stream else 0 for stream in (bm25, vector)]
    question = reading_question(question)
    span = reader.read(question, doc.text)
    row = features(question, doc.text, span, positions)
    return probability(row, weights), span, row[7]


def reject(score, span, overlap, cutoff):
    # 只对高重合且阅读器更倾向空答案的文段使用负向判别。
    return overlap >= .30 and span.margin < 0 and score < cutoff


def can_recover(question, doc, reason, bm25, vector):
    if reason not in {"unresolved","relation_missing","insufficient_nli","hard_constraint"}:
        return False
    if bm25[:1] != [(doc.doc_id, doc.chunk_id)] or vector[:1] != bm25[:1]:
        return False
    if evidence.rejection(question, doc) != "entity_missing":
        return False
    if evidence.rejection(question, doc, check_subject=False):
        return False
    if relevance.conflict(question,doc) or sufficiency.unsupported(question,doc):
        return False
    q, body = clean(question), clean(doc.text)
    # 建筑物可能只出现在附近景点列表中，要求主体和建造关系同句。
    building = re.match(r"^(.{2,24}?)(?:是)?(?:于何时|何时|哪年)?(?:兴建|建造|始建|建成|竣工)", q)
    if building and not any(building[1] in sentence and re.search("兴建|建造|始建|建成|竣工|建于", sentence)
                            for sentence in re.split("[。！？；]", evidence.compact(doc.text))):
        return False
    return len(q) >= 6 and (body.startswith(q[:3]) or q[:6] in body)


def approval_rule(question, passage):
    """审批的是非题常需对照范围，不能仅凭未抽出短答案否定整条规则。"""
    q = evidence.compact(question)
    if not re.search(r"批(?:准)?吗|要不要.*批|是否.*批", q):
        return False
    role = re.search(r"直属主管|部门负责人|部门经理|总经理|主管", q)
    days = re.search(r"(?<![一二两三四五六七八九十百0-9])([一二两三四五六七八九十]|[0-9]+)天", q)
    if not role or not days:
        return False
    number = str("零一二三四五六七八九十".index(days[1].replace("两", "二"))) if not days[1].isdigit() else days[1]
    text = evidence.compact(passage)
    return any(re.search(rf"(?<![0-9]){number}天", sentence) and role[0] in sentence
               and "审批" in sentence and re.search("超过|不满|含|以内|以上|至", sentence)
               for sentence in text.split("。"))


def refine(question, prior, reason, ranked, bm25, vector, scorer=assess):
    """只返回原始文段。弱信号、模型不可用或无候选时沿用上版。"""
    recovery = not prior
    if recovery and (not ranked or not can_recover(question,ranked[0],reason,bm25,vector)):
        return prior, Audit("unchanged")
    try:
        weights = load_weights()
        result = []
        audits = []
        for doc in prior or ranked[:1]:
            p,span,overlap = scorer(question, doc, bm25, vector, weights)
            if not 0 <= p <= 1 or not all(map(math.isfinite, (span.margin, span.confidence, overlap))):
                raise ValueError("Invalid score")
            if recovery:
                ok = (0 <= span.start < span.end <= len(doc.text) and p >= .60 and span.margin >= 3.0 and span.confidence >= .70
                      and bool(clean(doc.text[span.start:span.end]))
                      and clean(doc.text[span.start:span.end]) not in clean(question))
                label = "restored" if ok else "not_restored"
            else:
                ok = not reject(p, span, overlap, weights["cutoff"])
                label = "kept" if ok else "unanswerable"
                if not ok and approval_rule(question, doc.text):
                    ok, label = True, "approval_rule"
            if ok:
                result.append(doc)
            audits.append(Audit(label,p,span))
        return result, audits[0]
    except Exception as exc:
        logging.getLogger("uvicorn.error").warning("Reader unavailable: %s", type(exc).__name__)
        return prior, Audit("reader_error")


def decide(question, ranked, limit, bm25, vector):
    prior, reason = sufficiency.decide(question, ranked, limit, bm25, vector)
    return refine(question, prior, reason, ranked, bm25, vector)

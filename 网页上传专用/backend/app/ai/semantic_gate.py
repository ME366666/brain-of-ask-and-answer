"""只复核被旧规则拒绝的实体边界。先前通过的结果不重排，不放宽年份等条件。"""
from dataclasses import dataclass
import logging
import re

from . import evidence, understanding


@dataclass(frozen=True)
class Review:
    reason: str
    entity: str = ""
    source: str = ""
    nli: understanding.Inference | None = None


NAMES = {"GPE", "LOC", "FAC", "PERSON", "ORG", "PRODUCT", "WORK_OF_ART", "EVENT", "LAW"}
MODIFIER = re.compile(
    r"比较|喜欢|首先|首次|起初|最初|最早|最晚|最常|原本|原来|曾经|曾被|现今|现任|现$|目前|后来|最先|主要|通常|一般|常常|大约|又被|具体|究竟|大致|正式|最为|经常|现在|最喜欢|常被|最著名"
)


def grounded_name(anchor, mentions, text):
    # 不因名称的前缀重合就把不同的站、物种、机构视为同一实体。
    if not anchor or anchor.endswith(("站", "车站")):
        return "", ""
    for span in mentions:
        name = evidence.compact(span.text)
        if span.label not in NAMES or span.confidence < .80 or len(name) < 2 or name not in anchor:
            continue
        prefix, _, suffix = anchor.partition(name)
        if prefix and not re.fullmatch(r"(?:第[一二三四五六七八九十\d]+位|首位|首次)?(?:登上|到达|发现|提出|创立|建立|担任|获得)", prefix):
            continue
        if suffix and not MODIFIER.fullmatch(suffix):
            continue
        if name in text:
            return name, "ner"
        if span.label == "LOC" and name.endswith("山脉") and len(name) >= 4 and name[:-1] in text:
            return name[:-1], "ner_geo"
    comparison = re.fullmatch(r"(?:与|跟|和|同|相对于)(.{2,16}?)(?:相对|相反|对应|相比|相似|不同)", anchor)
    if comparison and comparison[1] in text:
        return comparison[1], "comparison"
    # BIOES 模型对专业名词可能不输出标签，只有修饰语前的完整词在原文出现才复核。
    part = MODIFIER.split(anchor, maxsplit=1)[0].rstrip("的")
    if part != anchor and len(part) >= 2 and part in text and part not in evidence.COMMON:
        return part, "modifier"
    return "", ""


def proposition(q, name, source):
    if source == "comparison":
        return f"{name}有相对的现象。" if "相对" in q else f"文中比较了{name}与另一种现象。"
    # 把问句转成可由原文验证的存在性陈述，避免向 NLI 输入问号或猜测具体答案。
    q = q.replace(name + "脉", name) if source == "ner_geo" else q
    q = re.sub(r"^第[一二三四五六七八九十\d]+位", "", q)
    actor = re.fullmatch(r"(.+?)的(.+?)(?:叫什么名字|叫什么|是谁|是哪位)\??", q)
    if actor and re.match(r"登上|发现|提出|创立|建立|发明|参加|担任|获得|到达", actor[1]):
        return f"有{actor[2]}{actor[1]}。"
    q = re.sub(r"(?:比较|更)?喜欢|是由|开始|请问", "", q).rstrip("?的")
    if "谁" in q:
        return "有人" + q.replace("谁", "").replace(name, "") + "了" + name + "。"
    q = re.sub(r"在(?:哪里|何处|哪儿|什么地方)", "在某个地方", q)
    q = re.sub(r"哪一年|哪年|什么时候|什么时期|何时", "某个时期", q)
    q = re.sub(r"哪(?:个|种|支|家|位)|什么|多少", "某个", q)
    return q + "。"


def premise(doc, question, name):
    sentences = [s.strip() for s in re.split(r"[。！？\n]", doc.text) if s.strip()]
    # 同时保留介绍主体的句子和真正描述关系的句子，兼容长文本后半段。
    residual = question.replace(name, "")
    words = {residual[i:i+2] for i in range(len(residual)-1)}
    def relevance(sentence):
        text = evidence.compact(sentence)
        return sum(w in text for w in words) + .5 * (name in text)
    best = max(sentences or [doc.text], key=relevance)
    # 主题是来自原文的短名称，不把无关的百科介绍拼接到关系证据中。
    if name not in evidence.compact(best):
        return name + "。" + best[:205]
    return best[:260]


def structured_claim(q, doc):
    """前置状语和并列主语需要核对多个成分，不能只保留其中一个名字。"""
    body = evidence.compact(doc.text)
    pair = re.fullmatch(r"([\w-]{2,12}?)[和与]([\w-]{2,12}?)(?:之间|所含有)?的(.*?)"
                        r"(?:有?什么区别|区别是什么|有何不同|有哪些差异)\??", q)
    if pair:
        a, b, prop = pair.groups()
        for sentence in body.split("。"):
            if (a in sentence or body.startswith(a + ",")) and b in sentence and prop in sentence and re.search(
                    r"但|而|不同|差异|区别|比.+更", sentence):
                context = sentence if a in sentence else body.split("。")[0][:50] + "。" + sentence
                return a, "pair", f"{a}和{b}的{prop or '特征'}有差异。", context
    time = re.fullmatch(r"(?:何年|哪年|哪一年|何时)(.{6,})", q.rstrip("?"))
    if time:
        for sentence in body.split("。"):
            if time[1] in sentence and re.search(r"\d{3,4}年", sentence):
                return time[1], "date", f"某年{time[1]}。", sentence
    place = re.match(r"(?:最初|最早|起初)在(.{2,12}?)(?:居住|生活)", q)
    if place and re.match(re.escape(place[1]) + r"[是为,(]", body) and "居民" in q:
        for sentence in body.split("。"):
            if "居住" in sentence and re.search("居民[是为]", sentence):
                return place[1], "place", "当地曾有居民居住。", sentence
    action = re.fullmatch(r"(.{2,12}?)(设计|计划|方案|理论)首次提出(?:是什么时候|于哪年|于何时)\??", q)
    if action and re.match(re.escape(action[1]) + r"[是为,(]", body):
        for sentence in body.split("。"):
            if action[2] in sentence and re.search(r"\d{3,4}年首次提出", sentence):
                return action[1], "action", f"某年首次提出了这种{action[2]}。", sentence
    return None


def review(question, doc, mentions):
    q = evidence.compact(question)
    if evidence.STATION.match(q) or evidence.rejection(question, doc, check_subject=False):
        return Review("hard_constraint")
    anchor = evidence.subject_of(q)
    text = evidence.compact(doc.title + "。" + doc.text)
    structured = structured_claim(q, doc)
    if structured:
        name, source, claim, passage = structured
    else:
        if re.search(r"[和与].+(区别|不同|差异)", q):
            return Review("unresolved")
        name, source = grounded_name(anchor, mentions, text)
        if not name:
            return Review("unresolved")
        claim = proposition(q, name, source)
        passage = premise(doc, q, name)
        office = re.fullmatch(re.escape(name) + r"的?(现任.{2,6})是谁\??", q)
        if office and re.search(re.escape(office[1]) + "[为是]", passage):
            claim = f"{name}有{office[1]}。"
        if source == "ner" and re.fullmatch(re.escape(name) + r"(?:现今|目前)的职业有哪些\??", q):
            job = re.search(r"(?:目前为|现任|现为)([^，,。]{2,30})", passage)
            if job and name in passage:
                claim = f"{name}目前为{job[1]}。"
    relation = re.sub(r"某个地方|某个时期|有人|文中|[。了在的有是与]", " ", claim.replace(name, " "))
    phrases = re.findall(r"[\w-]{2,}", relation)
    if not structured and not any(term[i:i+2] in evidence.compact(passage)
               for term in phrases for i in range(len(term)-1)):
        return Review("relation_missing", name, source)
    scores = understanding.infer(passage, claim)
    # NLI 作为独立的负向把关，不能单独补造实体或覆盖明确矛盾。
    ok = scores.entailment >= .28 and scores.entailment - scores.contradiction >= .10
    return Review("accepted" if ok else "insufficient_nli", name, source, scores)


def decide(question, ranked, limit, bm25, vector):
    previous = evidence.select(question, ranked, limit)
    if previous or not ranked:
        return previous, Review("unchanged")
    first = ranked[0]
    key = (first.doc_id, first.chunk_id)
    if evidence.rejection(question, first) != "entity_missing":
        return [], Review("other_rule")
    if key not in bm25[:2] or key not in vector[:2] or key not in (bm25[0], vector[0]):
        return [], Review("insufficient_agreement")
    try:
        result = review(question, first, understanding.entities(question))
    except Exception as exc:
        logging.getLogger("uvicorn.error").warning("Entity review failed: %s", type(exc).__name__)
        return [], Review("model_error")
    return ([first] if result.reason == "accepted" else []), result


def enabled():
    from .. import config
    from .model_files import folder
    if config.ENTITY_REVIEW == "rules":
        return False
    return config.ENTITY_REVIEW == "neural" or all(
        (folder(kind) / f).is_file() for kind in ("ner", "nli")
        for f in ("config.json", "tokenizer.json", "model_quantized.onnx"))

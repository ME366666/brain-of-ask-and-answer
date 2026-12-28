"""对已经入选的证据做第二次核对。概率表示文段匹配，不代表最终答案可信度。"""
from dataclasses import dataclass
import math
import re
import logging

from . import evidence, semantic_gate, understanding


@dataclass(frozen=True)
class Signals:
    coverage: float
    agreement: float
    missing: tuple[str, ...]
    nli: understanding.Inference

    def vector(self):
        p = self.nli
        return [1., math.log((p.entailment + 1e-6)/(1 - p.entailment + 1e-6)),
                self.coverage, self.agreement, float(bool(self.missing))]


def missing_names(q, text, mentions):
    names = {evidence.compact(s.text) for s in mentions
             if s.label in semantic_gate.NAMES and s.confidence >= .85 and len(s.text) >= 2}
    # BIOES 常漏掉物种、概念等专业词。保留区分同属不同种的名称前缀。
    for pattern in (
        r"^(?:一般|通常|目前发现的|目前)?([\w-]{2,12}?)(?=喜欢|常以|通常|主要以|作为|后来|期间|,最高分布)",
        r"(?:提出|发现|发明)了?([\w-]{2,12}?)的(?:概念|理论|学说)",
        r"^([\w-]{2,12}?)(?:的|有哪些|有什么|通常|一般|主要)?(?:学名|俗名|别名|体长|栖息|分布|生活在|以什么为食)",
    ):
        match = re.search(pattern, q)
        if match and not re.search(r"^[这那它其该谁何本]|哪|什么|多少|[在的]", match[1]):
            names.add(re.sub("比较$|一般$|通常$", "", match[1]))
    return tuple(sorted(name for name in names if name not in text and name not in evidence.COMMON
                        and not (name.endswith("山脉") and name[:-1] in text)))


def measure(question, doc, bm25, vector):
    q = evidence.compact(question)
    text = evidence.compact(doc.title + "。" + doc.text)
    missing = missing_names(q, text, understanding.entities(question))
    # 查询常省略外文人名中间名，原文必须有明确的音译分隔符。
    def short_name(name):
        for i in range(2, len(name)-1):
            first, last = re.escape(name[:i]), re.escape(name[i:])
            if not re.search(first + "[·•・]" + last, question):
                continue
            pattern = (first + r"(?:[·•・][\u4e00-\u9fff]{2,8}){1,4}[·•・]" + last
                       + r"(?=$|[^\w·•・]|是|为|曾|在|于|的|出生|担任)")
            if re.search(pattern, doc.text):
                return True
        return False
    def shared_suffix(name):
        group = re.fullmatch(r"(.{2,8}?)(舰队|代表队|国家队|政府|军队|代表团|联队|选手|运动员)", name)
        return group and re.search(re.escape(group[1]) + r"[和与及、][\w]{2,6}" + group[2], text)
    missing = tuple(n for n in missing if not short_name(n) and not shared_suffix(n))
    body = re.sub(r"请问|什么时候|为什么|什么|多少|怎么|哪里|哪些|哪[个位年种]|是谁|哪儿|如何|谁|何时|[?,]", " ", q)
    grams = {w[i:i+2] for w in body.split() for i in range(len(w)-1)}
    coverage = sum(g in text for g in grams) / max(1, len(grams))
    key = (doc.doc_id, doc.chunk_id)
    agreement = sum(1/(1+stream.index(key)) for stream in (bm25, vector) if key in stream)/2
    # 不从问题补写缺失的实体，NLI 前提只包含标题和原文。
    passage = semantic_gate.premise(doc, q, "")
    claim = re.sub(r"谁|哪位", "某人", q)
    claim = re.sub(r"何时|哪年|什么时候", "某个时期", claim)
    claim = re.sub(r"为什么|怎么|如何", "因某种原因", claim)
    claim = re.sub(r"哪些|哪种|哪个|什么|多少|哪场|哪里|哪儿", "某个", claim)
    scores = understanding.infer(doc.title[:24] + "。" + passage, claim.rstrip("?")+"。")
    return Signals(coverage, agreement, missing, scores)


# scripts.calibrate_relevance 拟合的 L2 逻辑回归。顺序见 Signals.vector。
COEFFICIENTS = (-.73298331, .07055086, 2.45369823, 2.45710661, -3.31711983)


def confidence(signals):
    z = sum(w*x for w, x in zip(COEFFICIENTS, signals.vector(), strict=True))
    return 1/(1+math.exp(-z))


def threshold(signals):
    # 无名称冲突时弱重合也可能来自同义转述，不单凭检索排名拒答。
    if signals.agreement == 1:
        return .25
    return .40 if signals.agreement >= .5 else .50


def conflict(question, doc):
    """只有可直接核验的限定信息不符才否决高分候选。"""
    q = evidence.compact(question)
    text = evidence.compact(doc.title + "。" + doc.text)
    # 问句和条目首句指向不同的同类专名时，不因属性相同就认定可答。
    head = re.match(r"^([\u4e00-\u9fff]{3,16}?)(?=[(,是为])", evidence.compact(doc.text))
    named = re.match(r"^([\u4e00-\u9fff]{3,16}?)(?=的|位于|有哪|属于|建于|在|是|由|何时|曾|于|主要|分布|共有|面积|人口)", q)
    if head and named:
        a, b = named[1], head[1]
        suffix = re.search(r"(大学|中学|车站|公园|教堂|公司|街道|机场|铁路|博物馆|[站县市区乡镇村山岛河湖寺宫塔鱼鲷龙鸟属科队国省])$", a)
        short_b = re.sub(r"(?<=.)[市省县区](?=.{2,})", "", b)
        if (suffix and b.endswith(suffix[1]) and a not in text and b not in a
                and a not in short_b and not re.search("为什么|如何|怎么|什么|哪|喜欢|认为|人们", a)
                and not re.search(r"^(这|那|该|本|其|哪|什么|整个|目前|当地|所有|第一)", a)):
            return "different_entity"
    species = re.match(r"^([\w-]{2,12}?)的(?:正模标本|模式种|模式标本|模式产地|化石|学名|俗名|栖息地)", q)
    if species and "学名" in text and species[1] not in text and not re.search(
            r"这|该|它|其|哪|什么|动物|植物|物种|本属", species[1]):
        return "different_taxon"
    day = re.search(r"(\d{4})年(\d{1,2})月(\d{1,2})日", q)
    if day:
        year, month, date = map(int, day.groups())
        if not re.search(fr"{year}年.{{0,30}}?(?<!\d)0?{month}月0?{date}[日号]|"
                         fr"{year}[-/.]0?{month}[-/.]0?{date}(?!\d)", text):
            return "date_unbound"
    event = re.search(r"(?:奥林匹克运动会|奥运会|亚运会|全运会)(.{2,8}?)比赛", q)
    if event and not re.search("哪|什么|所有|各项", event[1]) and event[1] not in text:
        return "event_unbound"
    money = re.search(r"多少(美元|欧元|英镑|日元|人民币)", q)
    if money and money[1] not in text and not re.search(r"[$€£¥]|美金|元|镑", text):
        return "currency_missing"
    # 名称可能仅在目录、履历或举例中出现，不能代替所问的具体属性。
    for attribute, synonyms in (
        ("模式产地", "模式产地|模式地点|采集于|采自"),
        ("枢纽", "枢纽|基地|中心机场"),
        ("博士学位", "博士|phd|ph.d"),
        ("主教座堂", "主教座堂|主教堂|大教堂"),
    ):
        if attribute in q and not re.search(synonyms, text):
            return "attribute_missing"
    code = re.match(r"^([a-z]{2,}\d{0,5})系统", q)
    if code and not re.search(r"(?<![a-z0-9])" + code[1] + r"(?![a-z0-9])", text):
        return "identifier_missing"
    return ""


def unsupported_action(question, doc, signals):
    if signals.agreement >= .5 or signals.coverage > .4:
        return False
    action = re.search(r"到达|抵达|发现|发明|提出|创立|赢得|获得", question)
    if not action:
        return False
    variants = {"到达": "抵达|到达|到过|来到|登陆|登上", "抵达": "抵达|到达|到过|来到|登陆|登上",
                "创立": "创建|成立|创立|建立|创办", "赢得": "获得|赢得|夺得|荣获",
                "获得": "获得|赢得|夺得|荣获"}
    return not re.search(variants.get(action[0], action[0]), doc.text)


@dataclass(frozen=True)
class Audit:
    reason: str
    signals: Signals | None = None
    score: float | None = None
    recovery: understanding.Inference | None = None


def bound_claim(q, doc):
    """由完整实体和同句关系生成可验证的陈述。拒绝为无上下文代词猜测实体。"""
    body = evidence.compact(doc.text)
    sentences = body.split("。")
    pair = re.fullmatch(r"(.{2,14}?)[和与](.{2,14}?)的区别是(?:什么)?\??", q)
    if pair:
        a, b = [part.replace("式的", "式") for part in pair.groups()]
        for s in sentences:
            norm = s.replace("式的", "式")
            if a != b and a in norm and b in norm and re.search("不一样|不同|相反|差异", s):
                left, right = sorted((a, b), key=norm.index)
                attr = re.search(re.escape(left)+r"的(\w{2,6}?)(?:是|为|绘|有)", norm)
                if attr and right+"的"+attr[1] in norm:
                    return s, f"{left}和{right}的{attr[1]}不同。"
                return s, f"{left}与{right}不一样。"
    built = re.fullmatch(r"(.{2,14}?)(?:最初|最早)?由谁(?:建造|修建|建成)\??", q)
    if built:
        for s in sentences:
            if re.search(re.escape(built[1])+r"由[\w]{2,10}始建", s):
                return s, f"有人始建了{built[1]}。"
    special = re.fullmatch(r"(.{2,14}?)(?:最与众不同|最特别)的(?:地方)?是什么\??", q)
    if special:
        for s in sentences:
            if special[1]+"最特别的地方在于" in s:
                return s, f"{special[1]}有特别的地方。"
    event = re.fullmatch(r"(.{2,12}?)((?:取得|获得|赢得)的第[一二三]个.{2,8}?)是在哪场(?:赛事|比赛)上?\??", q)
    if event and event[1] in body.split("(")[0][:30]:
        for s in sentences:
            if s.startswith(("他"+event[2]+"是在", "她"+event[2]+"是在")) and re.search("比赛|赛事|联赛|决赛", s):
                return s, f"{s[0]}{event[2]}是在一次赛事中。"
    return None


def decide(question, ranked, limit, bm25, vector):
    old, review = semantic_gate.decide(question, ranked, limit, bm25, vector)
    try:
        if old:
            accepted = []
            audit = None
            for doc in old:
                signals = measure(question, doc, bm25, vector)
                score = confidence(signals)
                reason = conflict(question, doc)
                if score < .68 and unsupported_action(question, doc, signals):
                    reason = reason or "action_missing"
                if score < threshold(signals):
                    reason = reason or "weak_evidence"
                if audit is None:
                    audit = Audit(reason or "kept", signals, score)
                if not reason:
                    accepted.append(doc)
            return accepted, audit
        if review.reason in ("unresolved", "relation_missing") and bm25[0] == vector[0]:
            pair = bound_claim(evidence.compact(question), ranked[0])
            if pair and not conflict(question, ranked[0]):
                nli = understanding.infer(*pair)
                ok = nli.entailment >= .28 and nli.entailment - nli.contradiction >= .10
                return ([ranked[0]] if ok else []), Audit("restored" if ok else "uncertain", recovery=nli)
        return [], Audit(review.reason)
    except Exception as exc:
        logging.getLogger("uvicorn.error").warning("Relevance check failed: %s", type(exc).__name__)
        return [], Audit("model_error")

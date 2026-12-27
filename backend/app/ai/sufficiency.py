"""精排后的证据充分性检查。只核对当前文段，不跨来源拼接主体和属性。"""
import re

from . import evidence, relevance


# 对提问中明确出现的属性，允许证据使用同义表述或提供相应单位。
ATTRIBUTES = (
    (r"面积(?:多大|是多少|有多大|有多少)", r"平方|公顷|亩|km²|km2|占地"),
    (r"人口(?:有多少|为多少|是多少)|多少人口", r"人口|居民|住户|[万亿千百\d]人"),
    (r"天敌", r"天敌|捕食|掠食|猎食|捕杀"),
    (r"背景|取景", r"背景|取景|场景|故事发生|舞台|拍摄"),
    (r"末代|最后一任", r"末代|最后|亡国|终结|灭亡|废黜"),
    (r"首任|第一任", r"首任|第一任|首位|首届|首个|创始|成立时|第一位"),
    (r"结婚|婚礼", r"结婚|婚礼|成婚|嫁|娶|联姻|完婚|成亲"),
    (r"主场|主场馆", r"主场|主场馆|主体育场"),
    (r"海拔", r"海拔|公尺|米|高度|英尺"),
    (r"票房", r"票房|收入|收益|卖座"),
    (r"名称的由来|得名原因", r"得名|取名|名称|命名|称为|源自|由来|意为"),
    (r"创始人|创办人", r"成立|创建|创始|创办|创立|组建|建立|设立|发起"),
    (r"体型|体形", r"体型|体形|体长|身长|身高|体重|身形|长达|大型|小型|中型|公尺|厘米"),
)

GENERIC = re.compile(r"^(这|哪|该|他|她|它|其|本|此|谁|什么|如何|为何|多少|我们|目前|当时|一般|最早|主要)")
LOCATION = re.compile(r"位于|坐落|地处|设在|位处|设于|位在|坐落于|地理位置|地址|所在地|位居|处于|分布|[东西南北]部|境内")
NAME = r"[\w-]{2,22}?"


def explicit_subject(q):
    """只提取界限明确的主语，不把问句中的长修饰语拼成专名。"""
    patterns = (
        rf"^(?:什么是|何谓|请解释|请介绍)({NAME})$",
        rf"^(?:常见的|主要的)({NAME})(?:都)?有哪些$",
        rf"^({NAME})(?=是谁的|是(?:一个|一座|一种|哪个|什么|怎样)|是.{{2,18}}第几代|撤销前|去世后|死后|尾柄|位于哪|在哪|设在哪|坐落于哪|有多大|以什么为|有多少|流经|下辖|全长|的起讫点)",
        rf"^({NAME})的(?:末代|首任|面积|首都|人口|天敌|体型|身高|模式产地|创始人|创办人|主场|总部|出生地|父亲|母亲)",
    )
    for pattern in patterns:
        match = re.match(pattern, q)
        if match:
            name = re.sub(r"(?:一般|原来|主要|目前|通常|原本|最初|后来|总部|最早)$", "", match[1])
            if "有多少" in q and not re.search(r"(省|市|镇|县|区|村|队|院|校|鱼|鲀|龙|鸟|湖|山|岛|大学|公司|协会|车站|街道)$", name):
                continue
            if not GENERIC.search(name) and not re.search(
                    r"\d年|为什么|曾经|首次|最初|原本|是什么时候|不同|区别|体现|"
                    r"(?:出生|出现|成立|举行|举办|发生|发现|建立|开始|设置|建成|创办|建造|位于|比赛中|时|是)$", name):
                return name
    return ""


def local_fact(q, body, name):
    """有明确主体时，检查数字单位与属性能否在局部上下文中对齐。"""
    if not name or name not in body:
        return ""
    areas = [body[max(0,m.start()-40):m.end()+120] for m in re.finditer(re.escape(name), body)]
    if body.startswith(name):
        areas = [body]
    for ask, required in (
        (r"全长|多少公里|多少千米", r"公里|千米|公尺|里程|km|长度|[\d万]米"),
        (r"有多大|面积多大", r"面积|公顷|平方|亩|米|尺|km|长|宽|大小|大型|中型|小型"),
        (r"下辖多少|辖几个", r"下辖|辖有|管辖|辖区|行政区划"),
        (r"以什么为枢纽", r"枢纽|基地|中心机场"),
        (r"流经哪些", r"流经|流过|流入|穿过|经过|途经|贯穿"),
    ):
        if re.search(ask,q) and not any(re.search(required, a) for a in areas):
            return "fact_not_local"
    return ""


def role_conflict(q, body, title, sentences):
    """核对被问角色及其方向，避免把人物露面当作身份介绍。"""
    identity = re.fullmatch(r"([\w-]{2,18})(?:是谁|是什么人|是何人)", q)
    if identity:
        name = identity[1]
        if (name in body and name not in title and not body.startswith(name)
                and not GENERIC.search(name) and not re.search("的|为|任|叫|与|和|者|人|父|母|长|员|手|师|家|国王|总统|冠军|作者|导演|主角",name)):
            contexts = [s for s in sentences if name in s]
            if not any(re.search(re.escape(name)+r"(?:\([^)]*\))?(?:是|为|,|又名|担任|出生|曾任|来自|饰演|饰\))", s)
                       or re.search(r"(?:家|师|员|长|学者|作家|教授|选手|演员|医生|国王|导演|记者|主席|歌手|总统|爵士|领袖)"
                                    + re.escape(name), s) for s in contexts):
                return "identity_unbound"
    role = re.search(r"的(父亲|母亲|儿子|女儿|妻子|丈夫|女仆|老师|弟子|创始人|导演|作者|国王|皇帝)"
                     r"(?:是)?(?:叫(?:什么|啥)|是谁|哪位|名字|姓名|叫什么名字)", q)
    if role:
        synonyms = {"父亲":"父|爸爸|生父", "母亲":"母|妈妈", "儿子":"子|男孩", "女儿":"女",
                    "妻子":"妻|夫人|娶|配偶", "丈夫":"夫|嫁|配偶", "女仆":"女仆|女佣|侍女|佣人",
                    "老师":"师|教师|教授|教导|受业", "弟子":"弟子|学生|门生|徒弟",
                    "导演":"导演|执导|自导|导筒|导戏|导的|掌镜",
                    "创始人":"创始|创建|创办|成立", "作者":"作者|写|著|创作|撰|编|绘|作家"}
        if not re.search(synonyms.get(role[1],role[1]), body):
            return "role_missing"
    family = re.match(r"^([\w-]{2,20})的(父亲|母亲|儿子|女儿|兄弟|妻子|丈夫)", q)
    if family and family[1] not in title and not body.startswith(family[1]):
        name, relation = map(re.escape, family.groups())
        if (re.search(relation + r"(?:是|为|叫|名为)?" + name, body)
                and not re.search(name+r"(?:的|之)?"+relation, body)):
            return "kinship_direction"
    return ""


def unsupported(question, doc):
    q = evidence.compact(question).rstrip("?。")
    body = evidence.compact(doc.text)
    title = evidence.compact(doc.title)
    text = title + "。" + body
    sentences = [s for s in re.split(r"[。!?;\n]", body) if s]
    role = role_conflict(q, body, title, sentences)
    if role:
        return role
    taxon = re.fullmatch(r"([\w-]{2,14}?)(?:能否|能不能|是否可以|可以)(?:食用|吃)吗?", q)
    if taxon and "学名" in body and not GENERIC.search(taxon[1]):
        if not re.search(r"(?:^|[,:、]|俗名|又称|又名)" + re.escape(taxon[1]) + r"[(,是属为。]", body):
            return "taxon_suffix"
    ordinal = re.search(r"第[一二三四五六七八九十\d]+[颗座部位场届个种条](\w{3,10})$", q)
    if ordinal and ordinal[1] not in text and not re.search("哪|的|谁|什么|如何|时候|时间|是谁|[吗呢]",ordinal[1]):
        if re.search(r"(行星|卫星|物种|比赛|球队|国家|城市|电影|小说|作品|大学)$", ordinal[1]):
            return "ordinal_class"
    dated = re.match(r"^\d{4}年(?:至\d{4}年)?,?([\w-]{2,14}?(?:联赛|锦标赛|世界杯|奥运会|运动会|大赛))", q)
    if dated and dated[1] not in text and not re.search("参加|举办|获得|举行|夺得|赢得|在|的|哪",dated[1]):
        return "event_name"
    # 题目限定第一或最后，不能用另一端的同名事件作答。
    for requested, opposite in (("最后一", "第一"), ("第一", "最后一")):
        order = re.search(requested + r"([场届次位任座部个]\w{1,8}?)"
                          r"(?:是什么|是哪一场|是谁|是哪场|是哪次|叫什么)?$", q)
        if order and opposite + order[1] in body and requested + order[1] not in body:
            return "ordinal_conflict"

    name = explicit_subject(q)
    if name and name not in text and len(name) >= 3:
        # 保护行政区省略、人名缩写、条目括注等常见变体。
        short = re.sub("[省市县区·]", "", name)
        if (short not in re.sub("[省市县区·]", "", text) and "·" not in question
                and not re.search("和|与|及|的|年|在|为|后|前|曾|被|请问|何时|多少|怎么|[这那哪]|谁", name)
                and name not in evidence.COMMON and not body.startswith(name[:2])):
            return "subject_absent"

    local = local_fact(q, body, name)
    if local:
        return local
    for ask, support in ATTRIBUTES:
        if re.search(ask, q) and not re.search(support, body):
            return "attribute_absent"
    # 不能拿下属部分的面积或人口替代整体。
    whole = re.search(r"全([省市县区镇乡村国])(?:总)?(面积|人口)", q)
    if whole and not re.search(r"(?:全.|总|行政区域|辖区|区域|土地|占地)" + whole[2], body):
        if re.search(r"(?:种植|耕地|森林|建筑|水域|绿化|城区|流动|外来)" + whole[2], body):
            return "scope_conflict"
    kind = re.match(r"^(?:这|该|此)(?:座|个|所|条|部)?(岛屿|湖泊|河流|学校|电影|小说|球队)", q)
    if kind:
        types = {"岛屿":"岛", "湖泊":"湖", "河流":"河|江|溪", "学校":"学校|书院|中学|大学|小学",
                 "电影":"电影|影片|导演", "小说":"小说|著作", "球队":"球队|俱乐部|队伍"}
        if not re.search(types[kind[1]], text[:100]):
            return "referent_type"

    if name and name in body and name not in title:
        related = [s for s in sentences if name in s]
        # 仅在名单、相关作品、亲属关系中露面不等于被问属性属于该实体。
        if re.search(r"在哪(?:里|儿)?$|位于哪|设在哪|坐落于哪", q) and not body.startswith(name) and not re.search(
                "区别|不同|特点|差异|体现|优势|原因|特殊|重点|意义|问题|好处", q):
            if not any(LOCATION.search(s[pos.end():]) or re.match(r"(?:是|就|设|现)?在[^,。]{2,}",s[pos.end():]) or
                       re.search(r"(?:位于|坐落于).{2,32}的$|^.{2,12}的$", s[:pos.start()])
                       for s in related for pos in re.finditer(re.escape(name), s)):
                return "location_not_bound"
        if re.search(r"是谁的(?:儿子|女儿|孩子)", q):
            if not any(re.search(re.escape(name)+r".{0,14}(?:是|为|系|乃|之父|之母|的父|的母)", s)
                       for s in related) and not body.startswith(name):
                return "kinship_direction"
        if re.search("是(?:一座|一个|一种)?(?:什么样|怎样)|^什么是|是什么$", q):
            if name in ("株式会社","有限公司","股份有限公司","有限责任公司") and body.index(name)>0 and name+"是" not in body:
                return "suffix_only"
            if not body.startswith(name) and related and all(
                    re.search(r"另外|包括|分别是|之一|还有|列举|以及|例如|如同|诸如|、", s.split(name)[0])
                    and not re.match(r"(?:是|为|指|即|又称|属于)", s.split(name)[1]) for s in related):
                return "mention_only"
    for work in re.findall(r"《([^》]+)》", question):
        key = evidence.compact(work)
        if (key not in title and "《"+work+"》" not in doc.text and "作者" in q
                and not re.search("作者|撰|写|著作|创作|作家|发表于|出版|一书", body)):
            return "work_unbound"
        if key not in title and not body.startswith(key) and re.search("背景|主角|导演|作者|主演|结局", q):
            mentions = [s for s in sentences if key in s]
            if mentions and all(re.search(re.escape(key)+r"的?(?:续集|前传|续作|翻拍|改编)", s) for s in mentions):
                return "different_work"
    return ""


def refine(question, chosen, audit, ranked, bm25, vector):
    if chosen:
        reasons = [unsupported(question, doc) for doc in chosen]
        return [doc for doc, reason in zip(chosen,reasons) if not reason], reasons[0] or "kept"
    # “特殊性体现在哪里”不是询问地址。仍需原站名、同句独特性描述和双路第一。
    if ranked and audit.reason == "other_rule":
        doc = ranked[0]
        q = evidence.compact(question)
        key = (doc.doc_id, doc.chunk_id)
        station = evidence.STATION.match(q)
        if (station and bm25[:1] == vector[:1] == [key] and
                re.search(r"(?:特点|独特性|特殊性|特殊之处)(?:体现)?在哪里", q) and
                evidence.rejection(question, doc) == "location_unbound" and
                not evidence.rejection(question.replace("在哪里", "为何"), doc)):
            name = station[0]
            if any(name in s and re.search("唯一|独有|独特|特殊|首个|首座", s)
                   for s in evidence.compact(doc.text).split("。")):
                return [doc], "feature_not_address"
    return [], audit.reason


def decide(question, ranked, limit, bm25, vector):
    chosen, audit = relevance.decide(question, ranked, limit, bm25, vector)
    return refine(question, chosen, audit, ranked, bm25, vector)

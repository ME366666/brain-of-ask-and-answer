"""精排后的证据核对。只检查原始问题与真实文段，绝不改写召回列表。"""
import re
import unicodedata

from ..schemas import Chunk


def compact(text):
    text = unicodedata.normalize("NFKC", text).casefold()
    return re.sub(r"[\s·•・「」“”《》]", "", text)


STAGE = r"(?:总决赛|半决赛|决赛|预赛|开幕式|闭幕式)"
VENUE = re.compile(r"哪里|哪儿|何处|哪个城市|什么地方|地点|地址|哪座城市")
LINK = re.compile(r"换乘|转乘|转车|交汇|交会")
STATION = re.compile(r"^([\w-]{1,16}?)(?:地铁站|火车站|车站|站)(?=的|是|可|在|能|位于|坐落|地处|地址|由|有|属|哪|怎么|如何|[?,])")
# 只在问题句首和显式属性之间提取主语，避免把整段自然语言误判成专名。
SUBJECT = re.compile(
    r"^([\w-]{2,18}?)(?=的(?:[^\W\d_]{1,10})(?:是|叫|为|有|在|由|属|哪|什么|多少|谁)"
    r"|是(?:哪|什么|谁|何|怎么|由|一个|位于)|位于|坐落于|诞生于|出生于|成立于|属于|由谁|在哪(?:一|个|年|里)|于哪|何时|哪年)"
)
NUMBER = re.compile(r"\d|[一二三四五六七八九十百千万亿两零〇]+(?:年|月|日|天|米|人|个|次|万|亿|岁|种|条|位|元|公里)")


PREDICATE = re.compile(
    r"现在|目前|主要|曾经|开始|关于|作为|存在于|效力|提出|前往|分布|栖息|体长|身高|体重|幼鱼|幼体|成年后|出生|逝世|"
    r"一般|通常|常常|经常|大多|最早|常见于|生活在|生活于|居住在|生长在|产自|"
    r"成立于|加入|毕业于|就读|出于|被评为|在(?=\d{4}|哪|什么)|(?=\d{4}年)"
)
COMMON = {"学校", "公司", "单位", "组织", "部门", "同事", "学生", "老师", "用户", "员工", "我国", "当时", "比赛"}


def subject_of(q):
    # 时间和动作不属于名称。没有可靠边界的口语问句，仍交给语义精排。
    text = re.sub(r"^\d{4}(?:[–—-]\d{2,4})?年(?:代|度)?(?:\d+月)?[,]?", "", q)
    match = SUBJECT.match(text)
    predicate = PREDICATE.search(text)
    if not match and not predicate:
        return ""
    end = min(len(match[1]) if match else len(text), predicate.start() if predicate else len(text))
    anchor = re.split("在|曾于|正于", text[:end])[0].rstrip("的")
    if (not 2 <= len(anchor) <= 16 or anchor in COMMON or not re.fullmatch(r"[\w-]+", anchor)
            or anchor.endswith(("用", "中", "后", "时", "称"))
            or re.search(r"谁|哪|怎么|这|那|什么|他|她|它|我们|如何|请假|员工|需要|可以|为何|为什么|多少|是否|几|哪些", anchor)):
        return ""
    return anchor


def subject_present(subject, text):
    if subject in text:
        return True
    # 在条目开头显式出现的名称优先于被误连到其后的自然语言描述。
    head = re.match(r"^([\w-]{2,16})[(:，,。]", text.split("。", 1)[-1])
    if head and subject.startswith(head[1]) and re.match(
            r"^(?:最|也|常|可|曾|多|因|又|原|所|被|已|有|以|从|自|对|能|将|属于)", subject[head.end(1):]):
        return True
    # 长名称可有括注和别名，短名尤其不能仅凭共用的机构后缀匹配。
    if len(subject) <= 3 or subject.endswith(("鱼", "鲷", "鸟", "兽", "雉", "猫", "犬", "属", "种")):
        return False
    pairs = {subject[i:i+2] for i in range(len(subject)-1)}
    return any(sum(p in sentence for p in pairs) >= .65 * len(pairs)
               for sentence in re.split(r"[。！？;]", text))


def station_reason(q, stem, title, body):
    name = re.compile(re.escape(stem) + r"(?:地铁站|火车站|车站|站)")
    # 顿号不分割，保留并列线路。逗号后的省略主语只能延续当前主语。
    related = []
    current = bool(name.fullmatch(title))
    named = current
    for clause in re.split(r"[。！？;，,]", body):
        matched = name.search(clause)
        if matched:
            prefix = clause[:matched.start()]
            if prefix and not re.search(r"在|至|到|于|的|与|和|是|从|经|线|站|地铁|铁路|名为|[(:]", prefix[-2:]):
                current = False
                continue
            current = not re.search(r"站|相邻|附近|通往|经过", prefix)
            named = True
            related.append(clause)
        elif current and clause.startswith(("该站", "本站", "车站", "位于", "坐落", "地处",
                                            "地址", "可换乘", "可转乘", "是一个")):
            related.append(re.sub(r"^(本站|该站|车站)", "", clause))
        elif clause and not re.match(r"^是[^站]{0,35}(?:车站|地铁站)$", clause):
            current = False
    if not named:
        return "entity_missing"
    if VENUE.search(q):
        for clause in related:
            match = name.search(clause)
            tail = clause[match.end():] if match else clause
            if re.search(r"不详|未知|待定|未公布", tail):
                continue
            if re.search(r"^(?:\([^)]*\))?(?:是一个|是|的)?(?:位于|地处|坐落|设在|地址[为是:]|在).{2,}", tail):
                return ""
            if match and re.search(r"(?:位于|地处|坐落在)[^站]{2,35}的$", clause[:match.start()]):
                return ""
        return "location_unbound"
    if LINK.search(q):
        for clause in related:
            if not LINK.search(clause):
                continue
            if re.search("哪两条|哪2条|两条线路", q):
                if len(set(re.findall(r"(?:\d+|[一二三四五六七八九十]+)号线|[\u4e00-\u9fff]{1,6}?线(?!路)", clause))) < 2:
                    continue
            return ""
        return "transfer_unbound"
    return ""


def rejection(question: str, doc: Chunk, *, check_subject=True) -> str:
    """空串表示可保留。原因码只用于离线审计，不含用户输入。"""
    q = re.sub(r"^(?:请问一下|请问|我想知道|请告诉我|请介绍一下|关于)", "", compact(question))
    title, body = compact(doc.title), compact(doc.text)
    text = title + "。" + body
    if re.match(r"^(?:本次|这次|该场|那场|这场|本届|这届|该届)?" + STAGE, q) and VENUE.search(q):
        return "event_unspecified"
    stage = re.search(STAGE, q)
    if stage and VENUE.search(q):
        event = q[:stage.start()].rstrip("的")
        if event and not subject_present(event, text):
            return "entity_missing"
        if not any((event in s or event in title) and stage.group() in s
                   and re.search(r"(?:在|于)[^，,。]{2,30}(?:举行|举办|进行|开赛)|(?:地点|场馆|赛场)[:为是]", s)
                   for s in re.split(r"[。！？;]", body)):
            return "venue_unbound"
    station = STATION.match(q)
    if station and not re.search(r"哪|什么|怎么|多少|几个|这座|这个|火车$|地铁$|^网$|^车$", station[1]):
        reason = station_reason(q, station[1], title, body)
        if reason:
            return reason
    else:
        station = None
    for name in re.findall(r"《([^》]{2,60})》", question):
        if compact(name) not in text:
            return "work_missing"
    years = re.findall(r"(?<!\d)([12]\d{3})(?=年|[–—-]\d{2,4}年)", q)
    for year in years:
        if year not in text and not any(int(start) <= int(year) <= int(end)
                                        for start, end in re.findall(r"(\d{4})年?[至到–—-](\d{4})年", text)):
            return "year_mismatch"
    anchor = "" if station else subject_of(q)
    # 工资下限是所问属性，适用岗位或人群仍须与证据匹配。
    if re.search(r"(?:工资|薪资|薪酬)的?(?:最低保障|下限|最低标准)", q):
        if not re.search(r"最低(?:工资|薪资|标准|保障)|不(?:得)?低于|下限", body):
            return "wage_floor_missing"
        anchor = re.sub(r"(工资|薪资|薪酬)(?:最低保障|下限|最低标准)$", r"\1", anchor)
    if check_subject and anchor and not subject_present(anchor, text):
        return "entity_missing"
    # 人名、作品与机构之外的事实问句，也不能只凭“是谁”“什么时候”等问法命中。
    if not station and re.search(r"哪[个一座国年位里]|何[时地人]|是谁|在哪里|叫什么|什么(?:地方|时期|名称)|多少(?:年|人|岁)", q):
        content = re.sub(r"请问|什么|哪里|哪[个一座国年位]|多少|时候|时期|何[时地人]|地方|名称|叫做|叫作|[的是在于谁有了为和与及由哪吗呢?]", " ", q)
        parts = re.findall(r"[\w-]{2,}", content)
        if parts and not any(part[i:i+2] in text for part in parts for i in range(len(part)-1)):
            return "topic_missing"
    if re.search(r"哪一年|哪年|多少年|多少人|多少米|多少岁|多少公里|几岁|几月几日", q):
        if not NUMBER.search(body):
            return "quantity_missing"
    if re.search(r"(?:出生|创立|建成|成立|逝世|去世)(?:时间|日期)|哪一年|哪年", q):
        if not re.search(r"\d{3,4}|\d+(?:年|世纪)|[〇零一二三四五六七八九十百]{2,}年", body):
            return "date_missing"
    return ""


def select(question, ranked, limit):
    accepted = []
    for doc in ranked:
        if not rejection(question, doc):
            accepted.append(doc)
            if len(accepted) == limit:
                break
    return accepted

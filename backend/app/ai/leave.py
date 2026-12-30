"""Annual leave questions. Compute only from recognized schedules in the active KB."""
import re
from dataclasses import dataclass

from .quantities import normalize
from .tables import NeedDetail
from .clauses import sections

TASKS = ("法定年休假按累计工龄有几天？", "公司福利年假按司龄额外增加多少天？")
CLARIFY = "你想问的是年假、病假还是事假？不同假别的额度和审批要求不同。"
ANNUAL = re.compile(r"年休?假|年休(?=有|能|几天|多少|$)")
OTHER = re.compile("病假|事假|婚假|产假|工伤假|丧假|育儿假|陪产假|调休|加班|所有假|各类假|全部假")
DAYS = re.compile(r"(?<![\d.])(\d{1,5})(?:个工作日|天)")
WORK = re.compile(r"(?:累计工作(?:年限)?|工龄|工作年限)(?:是|有|已)?满?(\d{1,2})年")
SERVICE = re.compile(r"(?:司龄|在(?:这家|本|我们)?公司(?:工作|入职|干|待)?|入职)(?:了|是|有|已)?满?(\d{1,2})年")
GENERIC = re.compile(r"(?:请问)?(?:那|如果)?(?:我|我们)?(?:每年|1年|今年|全年)?(?:累计|一共|总共)?"
                     r"(?:能不能|可不可以|可以|能|想|最多)?(?:请假|休假|请|休)?(?:连续|累计)?"
                     r"\d{1,5}(?:天|个工作日)假?(?:可以|行不行|行|能行|可不可以|够不够|能批|能休|可行)?[吗么呢啊?。!]*")


USED = re.compile(r"(?:已经|已|之前)(?:请|休|用)(?:了|过)?(\d{1,3})天")


BROAD = re.compile(
    r"(?:请问|想问一下)?(?:我|我们|员工)?(?:1年|每年|全年|今年|每1年)?(?:总共|一共|最多)?"
    r"(?:能|可以|有|可)?(?:享受|休|请|有|放|享有)?(?:多少天?|几天|多长时间)(?:的)?(?:假期|假|休假)[呢啊吗?。!]*")
ASK_TYPE = "你想问的是年假、病假还是其他假期？如果是年假，请告诉我累计工龄和本公司司龄。"


def context(question, previous):
    q = normalize(question)
    prev = normalize(previous)
    if BROAD.fullmatch(prev):
        if re.fullmatch(r"(?:我说的是|我指的是|是)?(年休?假|婚假|病假|产假|事假)[。!]*", q):
            return re.search(r"年休?假|婚假|病假|产假|事假", q)[0] + "有多少天？"
        if WORK.search(q) and SERVICE.search(q) and not OTHER.search(q) and not ANNUAL.search(q):
            return "年假多少天，" + question
    # Only carry over a pending duration after the user names the leave type.
    if GENERIC.fullmatch(prev) and re.fullmatch(r"(?:我说的是|我是说|就是|是)?年休?假[。!]*", q):
        return "年假，" + previous
    if not ANNUAL.search(prev) or OTHER.search(prev) or OTHER.search(q):
        return question
    if ANNUAL.search(q) and not (re.match("那|那么|如果", q) and DAYS.search(q)):
        return question
    if re.search("出差|请示|离职|报销|酒店|加班|工资|住宿|提前|补卡|审批|病假", q):
        return question
    used = USED.search(q)
    if not used and not GENERIC.fullmatch(q) and not ANNUAL.search(q):
        # Without a duration only accept replies supplying the requested years.
        remainder = SERVICE.sub("", WORK.sub("", q))
        if remainder == q or not re.fullmatch(r"[那我的是累计总在呢,。?]*", remainder):
            return question
    parts = [] if ANNUAL.search(q) else ["年假"]
    for label, pattern in (("工龄", WORK), ("司龄", SERVICE)):
        match = pattern.search(prev)
        if match and not pattern.search(q):
            parts.append(f"{label}{match[1]}年")
    if not used and USED.search(prev):
        parts.append("已用" + USED.search(prev)[1] + "天")
    if WORK.search(q) or SERVICE.search(q):
        prior_days = DAYS.findall(USED.sub("", prev))
        if len(prior_days) == 1 and not DAYS.search(q) and not re.search("提前|审批|已休|剩", prev):
            parts.append(f"计划休{prior_days[0]}天")
    return "，".join(parts + [question])


@dataclass(frozen=True)
class Request:
    days: int | None
    work: int | None
    service: int | None
    inferred: bool
    statutory_only: bool
    used: int | None = None


def parse(text, original):
    q = normalize(text)
    if BROAD.fullmatch(q):
        raise NeedDetail(ASK_TYPE)
    if not ANNUAL.search(q):
        if ((GENERIC.fullmatch(q) and re.search("请|休|假", q)) or
                re.fullmatch(r"(?:请问)?(?:我)?(?:想要|想|要|可以|能)?请假[吗啊?。!]*", q)):
            raise NeedDetail(CLARIFY)
        return None
    used = USED.findall(q)
    if len(used)>1:
        raise NeedDetail("请提供今年累计已休的年假总天数。")
    if used:
        q = USED.sub("额度", q).replace("剩","可用")
    if OTHER.search(q) or re.search(
            r"提前|流程|审批|材料|证明|申请时间|工资|折算|结转|跨年|兑换|分几次|剩|已休|扣|补偿|"
            r"多久前|要等|办理|几天前|工作日申请|预留|周末|双休|节假日|报销|出差|离职|[?;].+", q):
        return None
    statutory = bool(re.search("法定年休?假", q) and "福利" not in q)
    if ("福利年假" in q and "法定" not in q) or (statutory and not WORK.search(q)):
        return None
    days = DAYS.findall(q)
    work, service = WORK.findall(q), SERVICE.findall(q)
    if len(days) > 1 or len(work) > 1 or len(service) > 1:
        raise NeedDetail("请一次提供一组累计工龄、本公司司龄和计划休假的天数。")
    if not days and not re.search("多少天|几天|多少日|几日|多久|多长|天数|额度|多少假|多少年休?假|年休?假(?:有|是多少|一共)?多少", q) and not (
            text != original and (work or service)):
        return None
    if re.search(r"(?:19|20)\d{2}年|去年|明年|前年|试用期|兼职|实习生|新入职", q):
        raise NeedDetail("这类情况需要核对适用年份或员工身份的专门规定，请补充适用的制度或条款。")
    if re.search(r"半年|个月|小时|半天|天半|年半|年多|未满|不满|不足|不到|超过\d+年|小于|大于|[.\-]\d", q):
        raise NeedDetail("请按已满的整年填写累计工龄和本公司司龄，并用整天说明计划休假的天数。")
    w, s = int(work[0]) if work else None, int(service[0]) if service else None
    if w is not None and s is not None and s > w:
        raise NeedDetail("本公司司龄不应超过累计工龄，请核对这两个年限。")
    if days and int(days[0]) == 0:
        raise NeedDetail("请说明计划休几天年假。")
    # A question limited to total working years asks for the statutory band.
    statutory_only = not used and w is not None and not days and (
        statutory or (s is None and not re.search("一共|总共|合计|加上", q)))
    return Request(int(days[0]) if days else None, w, s, not ANNUAL.search(original), statutory_only, int(used[0]) if used else None)


# Only complete, ordered bands are safe to add. Other formats remain quotations.
STAT = re.compile(r"(?<!不)(?<!未)满(\d{1,2})年(?:不满(\d{1,2})年)?的[,，]年休假(\d{1,3})天")
BONUS = re.compile(r"司龄满(\d{1,2})年的?[,，]?(?:额外)?增加(?:福利年假)?(\d{1,3})天")


def bands(text, index):
    text = re.sub(r"\s+", "", text)
    if re.search("作废版本|停止执行|已废止|不再适用|仅适用|试用期|实习生", text):
        return []
    if index == 0:
        rows = STAT.findall(text)
        if not rows or rows[-1][1] or any(a[1] != b[0] for a,b in zip(rows, rows[1:])):
            return []
        pairs = [(int(lo), int(n)) for lo, _, n in rows]
    else:
        if not re.search("福利年假与法定年休假合并使用", text):
            return []
        pairs = [(int(lo), int(n)) for lo, n in BONUS.findall(text)]
    if len(STAT.findall(text)) + len(BONUS.findall(text)) != len(re.findall(r"\d+天", text)) or any(
            a >= b or x > y for (a,x),(b,y) in zip(pairs, pairs[1:])):
        return []
    return pairs


def _matching(rows, index):
    matches, fallback = {}, []
    for body, refs in sections(rows):
        if "[已隐藏]" in body:
            continue
        line = re.sub(r"\s+", "", body)
        if (STAT if index == 0 else BONUS).search(line):
            matches.setdefault(line, (body, refs))
        elif (index == 0 and re.search(r"年休?假(?:为|共|每年|每人每年|有|可休)?[一二三四五六七八九十两0-9]+天", line)
              and "福利年假" not in line):
            fallback.append((body, refs))
    if len(matches) > 1:
        raise NeedDetail("找到多份不同的年假规定，请确认适用的制度版本。")
    if matches and fallback:
        raise NeedDetail("年假天数还涉及其他条款，请确认适用的制度版本。")
    if matches:
        return next(iter(matches.values()))
    return fallback[0] if len(fallback) == 1 else ("", [])


def select(rows, index):
    return _matching(rows, index)[1]


def value(rules, years):
    return max((n for lower, n in rules if years is None or years >= lower), default=None)


def summary(req, evidence):
    stat_text, stat_refs = _matching(evidence, 0)
    statutory = bands(stat_text, 0)
    stat_links = "".join(f"[{evidence.index(c)+1}]" for c in stat_refs)
    base = value(statutory, req.work)
    if req.statutory_only:
        if base is None:
            return "当前条款无法确定该工龄对应的天数。"
        return f"累计工龄 {req.work} 年，按法定年休假条款可休 {base} 天 {stat_links}。如需合计福利年假，请补充本公司司龄。"
    bonus_text, bonus_refs = _matching(evidence, 1)
    bonus = bands(bonus_text, 1)
    bonus_links = "".join(f"[{evidence.index(c)+1}]" for c in bonus_refs)
    if not statutory or not bonus or (
            evidence[0].kb_id, evidence[0].doc_id) != (evidence[-1].kb_id, evidence[-1].doc_id):
        return "已找到相关条款，但无法确认两项额度是否适用同一套规则，暂不合计。"
    extra = value(bonus, req.service if req.service is not None else req.work)
    if base is None or extra is None:
        return "你提供的年限低于条款列出的起始档位，暂时无法确定个人年假额度。"
    total = base + extra
    personal = req.work is not None and req.service is not None
    label = "按你提供的年限，全年额度为" if personal else "按这两条规定，全年最多"
    result = f"{label} {total} 天（法定年休假 {base} 天 {stat_links} + 公司福利年假 {extra} 天 {bonus_links}）。"
    if req.used is not None:
        if not personal:
            return result + "请提供累计工龄和本公司司龄，才能扣除已休天数。"
        if req.used > total:
            return result + f"你填写的已休 {req.used} 天超过全年额度，请核对假别和记录。"
        total -= req.used
        result += f"按你提供的已休 {req.used} 天计算，剩余 {total} 天。"
    if req.days is not None:
        if req.days > total:
            result = f"{req.days} 天超过了年假额度。" + result
            if req.used is not None:
                result += f"还差 {req.days-total} 天。"
        else:
            result += f"{req.days} 天未超过这个上限，能否休满还要看个人额度、已休天数和审批结果。"
    if req.inferred and req.days is not None:
        result = "如果你指的是上文的年假，" + result + "如果还包括病假、事假等，请说明具体假别。"
    if not personal and (req.days is None or req.days <= total):
        missing = "和".join(name for name, years in (("累计工龄", req.work), ("本公司司龄", req.service)) if years is None)
        result += f"要核算个人额度，请补充{missing}。"
    return result

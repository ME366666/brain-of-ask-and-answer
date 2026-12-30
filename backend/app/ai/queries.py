"""B 负责的检索表达。扩展文本仅用于召回，不进入回答和引用。"""
import re
from . import dialogue, leave, tables


def scenario(question: str) -> str:
    if re.search("刚入职|新入职|新员工", question) and re.search("年休?假", question):
        return "新入职员工申请年休假，按休假办理流程提交申请。"
    if re.search("年休?假", question) and re.search("流程|怎么请|如何请|怎么申请|如何申请|办理步骤", question):
        return "所有假期办理流程，员工提交请假申请。"
    return ""


def variants(question: str) -> tuple[str, str, str]:
    """按原问、简写、情境或同义改写的顺序提供三轮查询。"""
    q = question.replace("年休假", "年假").replace("薪资", "工资").replace("辞职", "离职")
    q = re.sub("年假怎么请|如何请年假|怎么请年假|年假如何申请", "年假申请", q)
    brief = re.sub(r"请问|需要|如何|怎么|多少|几天|哪些|什么|[？?。！!，,\s]", "", q)
    if not brief or brief == question:
        brief = "查询 " + q
    expanded = q.replace("年假申请", "年假办理流程").replace("年假", "年休假")
    hint = scenario(question) or "相关规定及办理条件"
    return question, brief[:2000], (hint + " " + expanded)[:2000]


TOPICS = re.compile("年休?假|婚假|育儿假|病假|产假|丧假|离职|辞职|工资|薪资|补卡|报销|调休|加班|出差|住宿|酒店|培训|考勤")
GROUPS = re.compile("研发岗位|试用期员工|试用期|正式员工|新入职员工|新员工|普通员工|实习生|主管|总监|部门经理|项目经理")
CHANGE_GROUP = re.compile(rf"(?:那)?(?:换成|改成|如果是)({GROUPS.pattern})呢?[？?]?")
CITY = re.compile(r"(?:到|去|前往|在)([一-鿿]{2,6}?)(?:出差|[，,]|的酒店|住宿)")
STAY = re.compile(rf"^(?:那|如果)?(?:我)?(?:这个)?(?:{GROUPS.pattern})?住[一二两三四五六七八九十0-9]+晚")


INTRO = re.compile(r"^(?:请问(?:一下)?|想问一下|我想问一下)?[，, ]*(?:我是|我们是|作为)?[，, ]*")
APPROVAL = re.compile(r"^(?:来|负责|进行)?(?:审批|批准|审核|签字|复核|批假)")


def applicant(previous: str):
    """保留申请人的位置，便于换身份时只替换原问中的该词。"""
    person = GROUPS.match(previous, INTRO.match(previous).end())
    if not person or APPROVAL.match(previous[person.end():].lstrip()):
        return None
    # 后续身份只在明确承担审批动作时排除，其余多人问法不猜测指代。
    for other in GROUPS.finditer(previous, person.end()):
        if not APPROVAL.match(previous[other.end():].lstrip()):
            return None
    return person


def resolve(question: str, previous: str) -> str:
    """明确替换人群时沿用原问。其他追问仅补足可确定的话题和人群。"""
    intent, question = dialogue.route(question)
    if previous and intent in ("explain", "brief"):
        return previous
    if previous:
        related = dialogue.related(question, previous)
        if related != question:
            person = applicant(previous)
            return (person[0] if person else "") + related
        if re.search("请假|请.{1,6}天假", question) and re.search("谁|审批|批准",question):
            return question
        follow = leave.context(question, previous)
        if follow == question:
            follow = tables.context(question, previous)
        if follow != question:
            return follow
    if not previous or TOPICS.search(question):
        return question
    person = applicant(previous)
    change = CHANGE_GROUP.fullmatch(question)
    if change:
        if person and TOPICS.search(previous):
            return previous[:person.start()] + change[1] + previous[person.end():]
        return question
    if STAY.match(question) and re.search("酒店|住宿", previous):
        cities = set(CITY.findall(previous))
        if len(cities) == 1 and not CITY.search(question):
            return f"到{cities.pop()}，住宿，{question}"
        return question
    if not (question.startswith(("他们", "它", "那么", "那", "还要", "这个", "这笔", "这些", "谁批", "能否", "可以"))
            or re.search("提前|审批|多少天|几天|怎么办理|哪些材料|怎么申请", question)):
        return question
    topics = set(TOPICS.findall(previous))
    if topics == {"加班", "调休"} and question.startswith(("这笔", "那笔")):
        topics = {"调休"}
    if len(topics) != 1:
        return question
    group = person[0] if person and not GROUPS.search(question) else ""
    return group + topics.pop() + "，" + question


def history_context(turns):
    previous = ""
    for turn in reversed(turns):
        if turn.result["status"] == "interrupted":
            continue
        report = turn.result.get("agent") or {}
        if report.get("outcome") == "guide" or dialogue.route(turn.question)[0] in ("hello", "thanks", "help"):
            continue
        previous = (report.get("conditions") or resolve(turn.question, previous)) if turn.result["status"] == "answered" else ""
    return previous

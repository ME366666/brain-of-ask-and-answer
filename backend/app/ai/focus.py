"""Select an answer span from verified evidence. Never replace the cited document."""
import re
from decimal import Decimal
from .quantities import normalize
from .tables import CODE, IMPACT, NeedDetail
from .clauses import sections


def approval(q, text, repeat=0, *, row=False):
    durations = re.findall(r"(?<![.\d-])(\d+(?:\.\d+)?)天", q)
    if len(durations) != 1 or not re.search("请假|假条|请.*天假", q) or re.search(r"产假|工伤|病假|婚假|以上|不到|半天|至|多天|提前|以内|以下|超过|至少|最多|不到|不满|[~到-]\d", q):
        return ""
    days = Decimal(durations[0])
    matches = []
    for line in text.splitlines():
        band = re.fullmatch(r"请假(\d+(?:\.\d+)?)天(以上)?(?:至(\d+(?:\.\d+)?)天)?(.+?审批)", normalize(line))
        if not band or not (band[2] or band[3]):
            continue
        lo = Decimal(band[1])
        if (days > lo if band[2] else days >= lo) and (not band[3] or days <= Decimal(band[3])):
            matches.append((band, ' '.join(line.split())))
    if len(matches) > 1 and row:
        raise NeedDetail("同一天数命中了多个审批范围，请确认适用的制度。")
    if len(matches) != 1:
        return ""
    band, original = matches[0]
    role = band[4].removesuffix("审批")
    if not re.fullmatch(r"[一-鿿]{2,12}", role):
        return ""
    if row:
        return original
    if not repeat:
        return f"请 {days} 天假，由{role}审批。"
    lower = ("超过 " if band[2] else "满 ") + band[1] + " 天"
    rule = lower + (f"、不超过 {band[3]} 天" if band[3] else "")
    if repeat == 1:
        return f"这次要找{role}。按审批表，{rule}的请假由{role}审批，你请的 {days} 天就在这个范围内。"
    return f"审批人是{role}。你请的是 {days} 天，适用的原文是“{original}”。"


def asks_approval(question):
    return bool(re.search(r"请假|假条|请.*天假", question) and re.search("审批|谁批|谁来批|批准|找谁|谁.{0,4}签字|谁.{0,4}签名", question))


def approval_sources(question, rows):
    """Resolve a range from the complete table, cite the original row."""
    if not asks_approval(question):
        return None
    q = normalize(question)
    matches = {}
    for text, refs in sections(rows):
        if "审批权限" not in text or re.search("已废止|不再适用|作废版本", text):
            continue
        line = approval(q, text, row=True)
        if not line:
            continue
        direct = next((c for c in refs if normalize(line) in normalize(c.text)), None)
        matches.setdefault(normalize(line), [direct] if direct else refs)
    if len(matches) > 1:
        raise NeedDetail("有多条审批规定符合这次请假，请确认适用的制度。")
    return next(iter(matches.values()), None)


def joint_approval(question, docs, explain):
    if len(docs) < 2 or not asks_approval(question):
        return ""
    for text, refs in sections(docs):
        if refs == docs and "审批权限" in text:
            return approval(normalize(question), text, explain)
    return ""


# Match the requested property, then select whole sentences including exceptions.
FACETS = (
    ("工资|薪资|计发|带薪", "工资|薪资|计发|带薪"),
    ("复工|返岗", "复工|返岗"),
    ("材料|病假条|挂号", "病假条|挂号|材料"),
    ("休完|领证|逾期|分开休|有效期", "休完|领证|逾期|有效期"),
    ("提前|多久前", "提前|事先"),
    ("同一部门|同时休|同期|比例", "同期|同时|比例"),
    ("多少天|几天|双休日|周末|节假日", r"享受|双休日|节假日"),
    ("跨年|结转", "结转|跨年"),
    ("打卡几次|每天打卡|每日打卡", "每日打卡"),
    ("漏打|补卡|忘记打卡", "补卡|漏打"),
)


def select(question, text, repeat=0):
    q = normalize(question)
    if asks_approval(question):
        return approval(q, text, repeat)
    if re.search("年休?假", q) and re.search("提前|多久前|几天前|预留|什么时候提|何时提|哪天提", q):
        lines = [s.strip() for s in re.split(r"(?<=。)|\n", text)
                 if re.search("年休?假", s) and "提前" in s]
        if len(lines) == 1 and not re.search("例外|除外|另有|但[凡是]?|特殊情况|紧急情况|否则", text):
            return lines[0]
    if "|" in text:
        fields = [part.strip() for part in text.split("|")]
        if CODE.search(q) and "故障代码：" in text:
            patterns = [(IMPACT+"|影响采集", "影响采集"), ("严重|等级", "严重等级"),
                        ("排查|解决|处理", "处理步骤"), ("触发|原因", "触发条件")]
            wanted = [name for pattern,name in patterns if re.search(pattern,q)]
            identity = [x for x in fields if x.startswith(("故障代码：","名称："))]
            selected = [x for x in fields if any(k in x.split("：")[0] for k in wanted)]
            if len(identity) == 2 and not wanted and re.search("什么意思|是什么|含义|名称", q):
                return " · ".join(identity)
            if identity and len(selected) == len(wanted) and wanted:
                return " · ".join(identity + selected)
        if "城市类别：" in text and "住宿" in text:
            roles = [r for p,r in [("普通员工","普通员工"),("经理|主管","经理/主管"),("总监","总监及以上")] if re.search(p,q)]
            if len(roles) == 1:
                selected = [x for x in fields if x.startswith(roles[0]+"：")]
                if len(selected)==1:
                    return " · ".join([x for x in fields if x.startswith("城市类别：")] + selected)
        return ""
    sentences = [s.strip() for s in re.split(r"(?<=。)\s*|\n\s*\n",text) if s.strip()]
    if len(sentences) < 2 or re.search("分别|以及|还有|全部|详细|总结|所有|例外|特殊情况",q):
        return ""
    intent_text = re.sub("提前几天|提前多少天", "提前", q)
    facets = [pattern for intent,pattern in FACETS if re.search(intent,intent_text)]
    if not facets:
        # Prefer distinctive terms shared with the question in unfamiliar documents.
        terms = set(re.findall(r"(?=([一-鿿]{2}))", re.sub("如何|什么|怎么|是否|可以|需要|多少", " ", q)))
        distinct = [term for term in terms if sum(term in s for s in sentences) == 1]
        candidates = [s for s in sentences if len(s) >= 6 and sum(t in s for t in distinct) >= 2]
        if len(candidates) != 1 or re.search("除外|例外|不得|禁止|不适用|另有|特殊|限制|但是|仅限|否则", text):
            return ""
        facets = [re.escape(candidates[0])]
    chosen = [s for s in sentences if any(re.search(pattern,s) for pattern in facets)]
    if not chosen or len(chosen) == len(sentences) or not all(any(re.search(p,s) for s in chosen) for p in facets):
        return ""
    if any(re.match("但|其中|上述|除|否则|然而|该|其余|此时",s) for s in sentences):
        return ""
    return "".join(chosen)


def excerpt(question, text):
    """Return only contiguous original text for source-bound rewriting."""
    span = select(question, text)
    if not span:
        return ""
    if span in text:
        return span
    if asks_approval(question):
        role = re.search(r"由(.+?)审批", span)
        rows = [line.strip() for line in text.splitlines()
                if role and normalize(line).endswith(role[1]+"审批")]
        return rows[0] if len(rows) == 1 else ""
    if "故障代码：" in text and "现场处理步骤：" in span and span.count(" · ") == 2:
        steps = span.split(" · ")[-1]
        return steps if steps in text else ""
    return ""

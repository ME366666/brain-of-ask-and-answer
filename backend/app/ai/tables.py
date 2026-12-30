"""Deterministic row lookup for explicit identifiers and table dimensions.

None delegates to hybrid retrieval. An empty match means the requested constraint
was not present, so a semantically similar row must not be substituted.
"""
from decimal import Decimal
import re
import unicodedata

from .quantities import normalize


def compact(s):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", s)).upper()


CODE = re.compile(r"(?<![A-Z0-9])ERR[\s_‐‑–—-]*(\d+)(?![A-Z0-9])", re.I)
MODEL = re.compile(r"GTE[\s-]*(\d+[A-Z]*)", re.I)
TIERS = (("一类城市", "北京|上海|广州|深圳|北上广深|一类城市"),
         ("二类城市", "省会|计划单列市|二类城市"),
         ("三类城市", "其他地级市|三类城市"),
         ("县城", "县城|乡镇"))


IMPACT = r"(?:会不会|是否会?|会|有可能)?(?:影响(?:数据)?采集|对(?:数据)?采集(?:有|造成|产生)?影响)"
APPROVAL = r"审批|谁批|批准|签字|谁来批|找谁批"
MONEY = r"\d{1,9}(?:\.\d{1,2})?万?(?:元|块钱|块)?"


def context(question, previous):
    if CODE.search(question) or not previous:
        return question
    q = normalize(question)
    codes = set(CODE.findall(previous))
    if len(codes) == 1 and re.fullmatch(
            rf"(?:那|那么)?(?:它|这个故障|这个错误|这个代码|该故障|这个)?(?:怎么处理|如何处理|怎么排查|严重吗|严重等级|触发条件|{IMPACT}|什么原因)[是什么呢吗啊?。!]*",
            q):
        return "ERR-" + next(iter(codes)) + " " + question
    if "报销" in previous and re.search(APPROVAL, previous):
        amount = re.fullmatch(rf"(?:那|那么|如果|换成|改成)?(?:是)?({MONEY})(?:呢|的话)?[?。!]*", q)
        if amount:
            return f"单笔报销{amount[1]}谁审批？"
    role = re.fullmatch(r"(?:那|那么|换成|改成|如果是)?(经理|主管|总监|普通员工|部门经理|总监及以上)呢?[?。!]*", q)
    if role and re.search("住宿|酒店|宾馆", previous):
        tiers = [name for name,pat in TIERS if re.search(pat,previous)]
        if len(tiers) == 1:
            replaced, count = re.subn("普通员工|部门经理|经理|主管|总监及以上|总监", role[1], previous)
            if count <= 1:
                return replaced if count else role[1] + previous
    return question


def amount_in_band(amount, text):
    values = [Decimal(n) for n in re.findall(r"\d+(?:\.\d+)?", text.split("|")[0])]
    if len(values)==2:
        return values[0] <= amount <= values[1]
    if len(values)==1:
        return ("以下" in text and amount<values[0]) or ("以上" in text and amount>values[0])
    return False


class NeedDetail(Exception):
    pass


def lookup(question, rows, enterprise=False):
    q = compact(question)
    if not rows:
        return [] if enterprise else None
    codes = set(CODE.findall(question))
    excel = [c for c in rows if c.title.lower().endswith(".xlsx")]
    errors = [c for c in excel if "故障代码：" in c.text]
    if codes and (enterprise or errors):
        if re.search("质保|保修|价格|多少钱|费用|保养周期|维修时长|维修.*(?:多久|几天|多少天)|负责人|谁负责|密码", q):
            return []
        matches = [c for c in errors if set(CODE.findall(c.text.split("|")[0])) & codes]
        if {code for c in matches for code in CODE.findall(c.text.split("|")[0])} != codes:
            return []
        return matches
    if enterprise and re.search(rf"{IMPACT}|严重等级|触发条件",q) and not re.search(
            "RS485|电压|温度|存储|网关|固件|协议|模型|握手|校验|缓存|告警|心跳|同步|电源|从站",q):
        raise NeedDetail("请补充故障代码或故障名称，以便核对相应记录。")
    indicators = [c for c in excel if "指示灯：" in c.text and "状态：" in c.text]
    if indicators:
        q = re.sub("快闪|快速闪动", "快速闪烁", q)
        matches = []
        for c in indicators:
            fields = dict(p.split("：",1) for p in c.text.split(" | ") if "：" in p)
            lamp = compact(fields["指示灯"])
            state = compact(fields["状态"])
            if lamp and state and lamp in q and state in q:
                matches.append((len(state), c))
        if matches:
            longest = max(size for size, _ in matches)
            return [c for size,c in matches if size==longest]
        if re.search("指示灯|[A-Z]{3}灯", q) and re.search("红色|蓝色|紫色|黄灯|绿灯|颜色|闪烁|慢闪|常亮", q):
            return []
    if not enterprise:
        return None
    ports = set(re.findall(r"LAN\d+",q))
    if ports and re.search("什么口|管理口|业务口|作用|用途|区别",q):
        return [c for c in rows if ports <= set(re.findall(r"LAN\d+",compact(c.text)))]
    if re.search("密码|密钥|口令",q):
        return []
    # Do not substitute a general allowance or hotel ceiling for an unmentioned expense.
    qualifiers = re.findall(r"宠物|托运|家属|陪同人员|积分|优惠券|停车|洗衣|行李|燃油|宠物费|保险|签证|儿童|配偶|机票退改",q)
    if any(not any(x in row.text for row in rows) for x in qualifiers):
        return []
    if MODEL.search(q) and any(not any(n in MODEL.findall(compact(c.text)) for c in rows)
                               for n in MODEL.findall(q)):
        return []
    if re.search("报销|差旅|出差",q) and re.search("电话|热线|邮箱",q):
        return [c for c in rows if re.search("电话|热线|邮箱",c.text) and "报销" in c.title]
    if "备机" in q and "颜色" in q:
        return [c for c in rows if "备机" in c.text and "颜色" in c.text]
    if re.search("备机",q) and not re.search("购买价格|型号列表|赔偿",q):
        return [c for c in rows if "备机借用" in c.text]
    if re.search("保修|质保|保内",q):
        incidents = re.findall("火灾|雷击|地震|电涌|水浸|拆机|改装|封条|机械性损伤|第三方软件|磨损|摔落",q)
        if incidents:
            return [c for c in rows if "不属于免费保修" in c.text and all(x in c.text for x in incidents)]
    if re.search("申请维修|维修申请|报修流程", q):
        return [c for c in rows if re.search("申请维修|维修申请|报修流程",c.text)]
    if re.search("住宿|酒店|宾馆|伙食|杂费|出差补贴",q) and not re.search(
            "超标|超出|事前|节省|合住|同性|票据|发票|明细|凭证|往返|餐食|驻场",q):
        tiers = [name for name,pat in TIERS if re.search(pat,q)]
        if not tiers:
            raise NeedDetail("请说明出差城市类别和员工职级，以便核对差旅标准。")
        columns = []
        if re.search("伙食|杂费|出差补贴",q):
            columns.append("伙食补贴：")
        if re.search("住宿|酒店|宾馆",q):
            columns.append("住宿标准")
        return [c for column in columns for c in rows if "城市类别：" in c.text and column in c.text and
                any(("三类城市" if t=="县城" and column=="伙食补贴：" else t) in c.text for t in tiers)]
    if "报销" in q and re.search(APPROVAL, q):
        money = normalize(question)
        amounts = re.findall(r"(?<![\d.,-])(\d{1,9}(?:\.\d{1,2})?)(万?)(?:元|块钱|块|(?=谁|由|找|需要|要|该|应|[?。!]|$))", money)
        if re.search("美元|欧元|日元|英镑|港元|余元|左右|大约|超过|不足|以上|以下|至|不到", money):
            raise NeedDetail("请提供以人民币元计的单笔确定金额，以便核对审批档位。")
        if len(amounts) != 1 or len(re.findall(r"\d+(?:\.\d+)?", money)) != 1:
            raise NeedDetail("请说明一笔报销的具体金额，例如“报销 2600 元由谁审批？”")
        number, unit = amounts[0]
        amount = Decimal(number) * (10000 if unit else 1)
        if amount <= 0:
            raise NeedDetail("请提供大于零的单笔报销金额。")
        matches = [c for c in rows if "单笔金额：" in c.text and amount_in_band(amount,c.text)]
        if len(matches)>1:
            raise NeedDetail("金额位于制度中两个审批档位的交界处，归属不明确，请向财务部确认。")
        return matches
    if re.search("火车|飞机|市内交通|座位|舱位|高铁",q) and not re.search("升舱|时长|超过",q):
        role = re.search("普通员工|总经理|主管|经理|总监|分管副总",q)
        if role:
            return [c for c in rows if "职级：" in c.text and role[0] in c.text.split("|")[0]
                    and not (role[0]=="经理" and "总经理" in c.text)]
    return None


def eligible(question, candidates):
    q = compact(question)
    devices = set(re.findall(r"LAN\d+|RS\d+|GTE-?\d+[A-Z]*",q))
    if devices:
        candidates = [c for c in candidates if all(x.replace("-","") in compact(c.text).replace("-","") for x in devices)]
    # A device model alone is not evidence for an arbitrary technical attribute.
    if MODEL.search(q):
        facets = re.findall(r"[A-Z]{2,}(?![A-Z])|重量|尺寸|颜色|价格|功耗|容量|寿命|频率|接口|质保|保修|备件|保养", MODEL.sub("", q))
        for facet in facets:
            if facet not in ("GTE",):
                candidates = [c for c in candidates if facet in compact(c.text)]
        if not re.search("适用型号|哪些型号|适用范围",q):
            candidates = [c for c in candidates if not c.text.startswith("适用型号")]
    return [c for c in candidates if not c.text.endswith(("：",":")) and "[已隐藏]" not in c.text]

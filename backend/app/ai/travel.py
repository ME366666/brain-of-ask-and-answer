"""Per-person hotel estimates using only the active library's tariff rows."""
from dataclasses import dataclass
from decimal import Decimal
import re

from .quantities import normalize, integer
from .tables import NeedDetail, TIERS

CITY = r"北京|上海|广州|深圳|一类城市|二类城市|三类城市|县城|乡镇|省会"
ROLE = r"普通员工|部门经理|经理|主管|总监及以上|总监"
RATE = r"(?:每晚|房费|单价|每夜|每天)(?:住宿费?|房费|价格|是|为|花)?(\d{1,7}(?:\.\d{1,2})?)(?:元|块钱|块)?"
NIGHTS = r"(\d{1,4})晚"
FOLLOW = rf"(?:那|那么|如果|改成|换成|换到|换|改为|我是|我|去|到|是|再|多|少|住|加|减|了|,|呢|吗|的话|怎么办|可以|多少钱|超标|[?!。]|{ROLE}|{CITY}|{NIGHTS}|{RATE})"
UNSUPPORTED = r"多人|两人|\d人|合住|补贴|税前|美元|欧元|港币|外币|家属|机票|餐费|交通费|停车|审批|积分|宠物|共计|折扣"


@dataclass
class Stay:
    city: str
    role: str
    nights: int
    price: Decimal

    def prompt(self):
        return f"{self.role}去{self.city}出差住{self.nights}晚，每晚{self.price}元"

    def tier(self):
        return next(name for name, pattern in TIERS if re.search(pattern, self.city))

    def calculate(self, rows):
        candidates = [r for r in rows if "住宿标准" in r.text and "城市类别：" + self.tier() in r.text
                      and "[已隐藏]" not in r.text]
        key = {"部门经理":"经理/主管","经理":"经理/主管","主管":"经理/主管","总监":"总监及以上"}.get(self.role, self.role)
        values = set()
        for row in candidates:
            matches = re.findall(r"(?:^|\|)\s*" + key + r"：\s*(\d+(?:\.\d+)?)\s*元(?:\s*(?=\||$))",row.text)
            if len(matches) != 1:
                raise NeedDetail("无法核对该职级的每晚标准，请确认适用的差旅制度。")
            values.add(Decimal(matches[0]))
        if not values:
            return None
        if len(values) > 1:
            raise NeedDetail("同一职级存在不同住宿标准，请确认适用的制度版本。")
        cap = values.pop()
        total = self.price * self.nights
        allowed = min(self.price, cap) * self.nights
        diff = total - allowed
        line = f"按单人住宿计算，{'超出标准 '+str(diff)+' 元' if diff else '费用在标准内'}。实际报销以审批为准。"
        cells = [("城市与职级", self.city+" · "+self.role), ("住宿费用",f"{self.nights} 晚 × {self.price} 元"),
                 ("每晚标准",f"{cap} 元"), ("实际费用",f"{total} 元"), ("标准内金额",f"{allowed} 元"), ("超出标准",f"{diff} 元")]
        answer = line + " [1]\n" + "\n".join(f"{k}　{v}" for k,v in cells)
        evidence = candidates[:1]
        policy = [r for r in rows if r.doc_id == evidence[0].doc_id and "超标准住宿需事前申请" in r.text]
        if diff and len(policy)==1 and "[已隐藏]" not in policy[0].text:
            evidence += policy
            answer += "\n超标准住宿需事前申请，请核对具体条件。[2]"
        return answer, evidence


def parse(question, previous=""):
    q = normalize(question)
    def nights_number(m):
        n = integer(m[0])
        return str(n) if n else m[0]
    q = re.sub(r"[一二三四五六七八九十两百零]+(?=晚)", nights_number, q)
    if previous and re.fullmatch(r"(?:再|多|少|减|加)\d+天[呢?]*",q) and parse(previous):
        raise NeedDetail("出差天数和住宿晚数可能不同，请确认完整行程中的住宿晚数。")
    old = None
    if previous and len(q)<90 and not re.sub(FOLLOW, "", q):
        old = parse(previous)
    if not old and not (re.search("出差|住宿|酒店|宾馆|住",q) and re.search("每晚|房费|单价|每夜",q)
                        and (re.search(NIGHTS,q) or re.search(r"\d+元|\d+块",q))):
        return None
    if re.search(r"\d{1,2}人|[两三四五六七八九]人|[+-]\d|[一二三四五六七八九十百千]+块|[0-9]千",q):
        raise NeedDetail("请提供单人住宿晚数和每晚的准确人民币价格。")
    if re.search(UNSUPPORTED,q) or re.search(r"[-~至到]\d+元|[.-]\d+晚|每晚\d+\.\d{3}",q):
        raise NeedDetail("目前支持单人的人民币住宿核算，请单独说明城市类别、职级、晚数和每晚房费。")
    cities, roles = re.findall(CITY,q), re.findall(ROLE,q)
    prices = re.findall(RATE,q)
    nights = re.findall(NIGHTS,re.sub(RATE,"",q))
    if any(len(x)>1 for x in (cities,roles,prices,nights)):
        raise NeedDetail("请一次核算一种行程，再通过追问修改条件。")
    if not any((cities,roles,prices,nights)):
        return None
    city = cities[0] if cities else old and old.city
    role = roles[0] if roles else old and old.role
    count = int(nights[0]) if nights else old and old.nights
    price = Decimal(prices[0]) if prices else old and old.price
    if old and nights and re.search(r"(?:再|多|加|减|少)住?\d+晚",q):
        count = old.nights + (-count if re.search("少|减",q) else count)
    missing = [name for name,v in (("城市类别",city),("员工职级",role),("住宿晚数",count),("每晚房费",price)) if not v]
    if missing or count < 1 or count > 366:
        raise NeedDetail("请补充或核对" + "、".join(missing or ["住宿晚数"]) + "，例如“普通员工去北京住5晚，每晚600元”。")
    return Stay(city,role,count,price)

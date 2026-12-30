"""Route conversational turns without allowing chat text to become policy evidence."""
import re
import unicodedata
from .quantities import normalize

SALUTE = r"(?:你好|您好|哈喽|嗨|嘿|哈啰|早上好|早安|上午好|中午好|下午好|晚上好|hello|hi|在吗|在不在)"
THANKS = r"(?:谢谢(?:你|您|啦)?|多谢|辛苦了|感谢(?:你|您)?|谢谢你的帮助|明白了|知道了|好的|收到|再见|拜拜)"
HELP = r"(?:你是谁|你是哪位|你是干什么的|你是做什么的|你叫什么(?:名字)?|介绍一下你自己|你能做什么|你能帮我做什么|你有什么功能|怎么使用你|你会什么|你能查什么)"
REVISIT = r"(?:为什么|为什么呢|为啥|为啥呢|为什么这么说|怎么得出的|理由是什么|解释一下|能解释一下吗|说说原因|确定吗|你确定吗|真的吗|依据是什么|再解释一下|展开说说|具体点|怎么判断的|能详细说说吗|再说一遍|为什么是这样|能说明一下原因吗|怎么判断的呢|详细解释一下|可以展开讲讲吗)"
SHORT = r"(?:(?:能不能|可以|请|能)?(?:再)?(?:简单|简洁|简短|通俗)(?:一?点儿?)?(?:说|讲|概括)(?:一下|下|说|讲)?(?:吗|呢|吧)?|只说重点|说重点|能不能简单说说|说人话|(?:请|能|可以|能不能)?(?:再)?(?:说得?|讲得?)?(?:简单|简短|简洁|通俗)一?点(?:儿)?(?:吗|呢|吧)?|用一句话(?:说|总结|概括)|简单说说|一句话概括)"
PREFIX = re.compile(rf"^(?:知澜[，,！! ]*)?(?:{SALUTE}|{THANKS})[啊呀啦嘛]?[，,！!。？?、\s]+", re.I)


def clean(text):
    return re.sub(r"[\s,，。!?！？~～、.]+", "", unicodedata.normalize("NFKC", text)).lower()


def _classify(text):
    q = clean(text)
    if len(q) <= 40:
        q = re.sub(r"^(?:小?知澜)", "", q)
        if re.fullmatch(REVISIT, q):
            return "explain", text
        if re.fullmatch(SHORT, q):
            return "brief", text
        if re.fullmatch(rf"(?:{SALUTE})?[呀啊]?{HELP}[呢呀啊]*", q):
            return "help", text
        if re.fullmatch(rf"(?:{THANKS})+[啊呀啦]*", q):
            return "thanks", text
        if re.fullmatch(rf"(?:{SALUTE}[呀啊嘛吗]*)+(?:小?知澜)?", q):
            return "hello", text
    # Never discard a substantive request just because it starts with a greeting.
    remainder = PREFIX.sub("", text.strip(), count=1)
    return "question", remainder or text


def split_turn(text):
    """Separate standalone social clauses without dropping policy conditions."""
    intent, question = _classify(text)
    if intent != "question":
        return intent, question, ""
    parts = re.findall(r"[^，,。！？!?；;\n]+[，,。！？!?；;\n]*", text)
    substantive, social = [], set()
    for part in parts:
        if not clean(part):
            continue
        kind, _ = _classify(part.strip("，,。！？!?；;\n "))
        if kind in ("hello", "thanks", "help"):
            social.add(kind)
        else:
            substantive.append(part)
    if not social:
        return intent, question, ""
    if not substantive:
        return ("help" if "help" in social else "thanks" if "thanks" in social else "hello"), text, ""
    kind, query = _classify("".join(substantive).strip("，,；; \n"))
    intro = "我是知澜，你的企业资料助手。" if "help" in social else ""
    return kind, query, intro


def route(text):
    return split_turn(text)[:2]


def topic(text):
    # Only a broad topic, never history, personal details or an old response.
    for pattern, label in (("年休?假","年假"), ("病假","病假"), ("婚假","婚假"),
                           ("请假|天假","请假"), ("出差|住宿|酒店","差旅"),
                           ("报销","报销"), ("ERR-|故障","设备故障")):
        if re.search(pattern, text, re.I):
            return label
    return ""


def fallback(intent, subject, again):
    if intent == "help_brief":
        return "我是知澜，帮你查资料、找出处。"
    if intent == "help_explain":
        return "我的作用是帮你从有权限查看的资料里找到答案，并标出原文，方便你自己核对。"
    if intent == "help":
        return "我是知澜。你可以直接描述遇到的问题，我会查找相关资料，帮你核对原文。"
    if intent == "thanks":
        return "不客气！" if not again else "随时可以继续问我。"
    if subject:
        return f"你好！想继续聊{subject}，还是查点别的？" if not again else f"我在。关于{subject}，还有哪里想确认吗？"
    return "我在。你可以直接把问题发给我。" if again else "你好！今天想查点什么？"


def safe_chat(text, subject):
    # A greeting must never carry a policy decision, an action confirmation or a citation.
    if not text or len(text) > 90 or not re.fullmatch(r"[一-鿿a-zA-Z ，。！？、,.!?～~]+", text):
        return False
    if re.search(r"审批|批准|天数|工资|金额|标准|规定|应当|必须|不得|无需|享受|允许|有权|上限|通过|已为|已帮|已提交|已完成|已发送|已办理|密码|密钥|验证码|账号|登录|网址|链接|[零一二三四五六七八九十百千万两]+[日天元年月次小时]", text):
        return False
    return all(not topic(sentence) or (topic(sentence) == subject and sentence.endswith(("？","?")))
               for sentence in re.findall(r"[^。！？!?]+[。！？!?]?", text))


def related(question, previous):
    q = normalize(question)
    if not previous:
        return question
    if re.search(r"请假|假条|请.{1,6}天假", previous) and re.search("谁|审批|批准|签字", previous):
        duration = re.fullmatch(r"(?:那|如果|改成|换成|那如果|那换成|那改成)?(?:请)?(\d+(?:\.\d+)?)天假?(?:的话)?[呢吗?。]*", q)
        if duration and not re.search("产假|工伤|病假|年假|婚假", previous):
            return f"请{duration[1]}天假谁审批？"
    topics = set(re.findall("病假|婚假|育儿假|年休?假|产假|事假", previous))
    if len(topics) == 1 and re.fullmatch(
            r"(?:那|那么|这个假|休假期间|那期间|期间)?(?:还|要|需要|必须)?"
            r"(?:工资怎么算|工资怎么发|工资|薪资|有工资|发工资|扣工资|带薪|多久休完|"
            r"什么时候休完|可以分开休|包含周末|算周末|什么时候需要复工证明|复工要什么证明|"
            r"什么材料|哪些材料|交什么材料|需要什么证明|可以结转|能跨年)[呢吗啊?。]*",q):
        return topics.pop()+"，"+question
    return question

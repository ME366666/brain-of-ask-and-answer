"""跨主题小样本，独立于人事制度规则，观察首轮召回和错误接受。"""
import os
if __name__ == "__main__":
    os.environ.update(GENERATION_MODE="extract", SEARCH_MODE="local", VECTOR_STORE="sqlite")

import json
from backend.app import config, retrieval
from backend.app.ai import local
from backend.app.schemas import Chunk, SearchIn

TEXTS = [
    "借阅图书的期限为三十天，到期前可在线续借一次。",
    "读者遗失借书证后，应尽快前往服务台挂失。",
    "自习室座位须通过校园小程序预约，签到超时十五分钟后释放。",
    "校内无线网络使用统一身份认证账号连接。",
    "宿舍水电费可在校园支付平台查询并缴纳。",
    "实验室仪器使用前，须完成安全培训并通过考核。",
    "学生证遗失须携带身份证及一寸照片到教务处补办。",
    "食堂消费记录可通过校园卡中心查询最近九十天的流水。",
]
QUESTIONS = [
    ("图书馆的书能借多久？", 1), ("借来的书还想多看几天怎么办？", 1),
    ("借书卡找不到了要去哪里处理？", 2), ("如何预订自习室的位子？", 3),
    ("学校的 WiFi 用什么账号登录？", 4), ("寝室电费用什么渠道交？", 5),
    ("想操作实验设备需要先做什么？", 6), ("学生证丢了补领要带哪些材料？", 7),
    ("能查多久以前的饭卡扣款？", 8), ("图书超期每天罚多少钱？", None),
    ("实验室周日几点开门？", None), ("宿舍每月赠送多少度电？", None),
]


def evaluate():
    docs = [Chunk(tenant_id="benchmark", kb_id="campus", doc_id="guide", chunk_id=str(i),
                  text=text, title="校园指南", location=f"第{i}条") for i, text in enumerate(TEXTS, 1)]
    rows = []
    for i, (question, target) in enumerate(QUESTIONS):
        req = SearchIn(request_id=str(i), tenant_id="benchmark", kb_id="campus",
                       user_id="trial", query=question)
        hits = local.search(req, docs)
        selected = retrieval.rerank(question, hits)
        predicted = int(selected[0].chunk_id) if selected else None
        rows.append(dict(question=question, expected=target, predicted=predicted,
                         correct=predicted == target, top5=[int(c.chunk_id) for c in retrieval.rrf(hits)[:5]]))
    return rows


if __name__ == "__main__":
    rows = evaluate()
    path = config.ROOT / "data" / f"campus-{config.RETRIEVAL_ENGINE}.json"
    path.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf8")
    print(config.RETRIEVAL_ENGINE, sum(r["correct"] for r in rows), "/", len(rows))
    for row in rows:
        if not row["correct"]:
            print(row)

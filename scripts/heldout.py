"""冻结的独立首轮检索协议。抽样不依赖模型、检索结果或关键词。"""
import hashlib
from pathlib import Path
import duckdb

PARQUET = Path(__file__).resolve().parents[1] / "data/cmrc2018-validation.parquet"
SHA256 = "c3d3116e5845b8d3c44a863c1e2f973817c9f10a52e503b079ac49d4366f78b2"


def sample():
    if hashlib.sha256(PARQUET.read_bytes()).hexdigest() != SHA256:
        raise ValueError("Expected frozen CMRC 2018 validation split")
    rows = duckdb.read_parquet(str(PARQUET)).fetchall()
    rows.sort(key=lambda r: hashlib.sha256(("qa-holdout-v1:" + r[0]).encode()).digest())
    distinct = {}
    for key, text, question, answers in rows:
        gold = [a.strip() for a in answers["text"] if a.strip()]
        if gold and any(a in text for a in gold):
            distinct.setdefault(text, (key, question, gold))
    # 前 128 篇作为检索库，前 60 篇各取一道正例。
    docs = list(distinct)[:128]
    cases = [(distinct[text][0], distinct[text][1], str(i)) for i, text in enumerate(docs[:60])]
    # 另选 20 道来源文段不在库内、且所有标注答案都不出现在库内的问题。
    for text in list(distinct)[128:]:
        key, question, gold = distinct[text]
        if not any(a in doc for a in gold for doc in docs):
            cases.append((key, question, None))
        if len(cases) == 80:
            break
    assert len(cases) == 80 and len({c[1] for c in cases}) == 80
    return docs, cases

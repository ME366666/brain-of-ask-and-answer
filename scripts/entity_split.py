"""CMRC 第二批。排除上轮全部候选文段、负例来源和同文问题，预先锁定顺序。"""
from functools import lru_cache
import hashlib
import json
import re
import unicodedata

import duckdb

from scripts.heldout import PARQUET, sample


def canonical(s):
    return re.sub(r"[\W_]+", "", unicodedata.normalize("NFKC", s).casefold())


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False).encode()).hexdigest()


@lru_cache(maxsize=5)
def split(version=2):
    previous, old_cases = sample()
    old_ids = {key for key, _, _ in old_cases}
    old_questions = {canonical(q) for _, q, _ in old_cases}
    rows = duckdb.read_parquet(str(PARQUET)).fetchall()
    blocked = {canonical(s) for s in previous}
    blocked.update(canonical(s) for key, s, _, _ in rows if key in old_ids)
    if version not in (2, 3, 4, 5):
        raise ValueError('Unsupported split')
    for earlier in range(2, version):
        prior_docs, prior_cases = split(earlier)
        blocked.update(canonical(t) for t in prior_docs)
        old_ids.update(key for key, *_ in prior_cases)
        old_questions.update(canonical(q) for _, q, *_ in prior_cases)
        blocked.update(canonical(t) for key, t, _, _ in rows if key in old_ids)
    rows.sort(key=lambda r: fingerprint((f"entity-v{version}", r[0])))
    pool, seen_docs, seen_queries = [], set(blocked), set(old_questions)
    for key, text, q, labels in rows:
        doc, question = canonical(text), canonical(q)
        answers = [canonical(a) for a in labels["text"] if canonical(a)]
        if doc in seen_docs or question in seen_queries or not any(a in doc for a in answers):
            continue
        seen_docs.add(doc)
        seen_queries.add(question)
        pool.append((key, text, q, answers))
    size = 64 if version == 5 else 128
    docs = [text for _, text, _, _ in pool[:size]]
    cases = [(key, q, str(i), "positive") for i, (key, _, q, _) in enumerate(pool[:60])]
    corpus = [canonical(s) for s in docs]
    negatives = [(key, q) for key, _, q, answers in pool[size:]
                 if not any(a in text for a in answers for text in corpus)]
    cases += [(key, q, None, "negative") for key, q in negatives[:40]]
    # 额外压力组按问题与单篇文段的连续双字覆盖率选取，不看检索排名或模型分数。
    def pairs(s):
        return set(zip(s, s[1:]))
    vocab = [pairs(s) for s in corpus]

    def coverage(item):
        tokens = pairs(canonical(item[1]))
        return max(len(tokens & words) for words in vocab) / max(len(tokens), 1)
    hard = sorted(negatives[40:], key=coverage, reverse=True)[:20]
    cases += [(key, q, None, "overlap") for key, q in hard]
    assert len(cases) == 120 and len(docs) == size, (len(pool), len(negatives))
    assert not set(corpus) & blocked
    assert not old_ids.intersection(c[0] for c in cases)
    assert not old_questions.intersection(canonical(c[1]) for c in cases)
    return docs, cases


if __name__ == "__main__":
    print(fingerprint(split()))

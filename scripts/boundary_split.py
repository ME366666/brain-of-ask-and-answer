"""按问句结构抽取自然边界样本。优先使用 test，其余从未用过的 train 分区抽取。"""
import hashlib
import re
from functools import lru_cache

import duckdb

from scripts.download_hyde import DATASET, DATA, fetch, download_validation
from scripts.entity_split import canonical, fingerprint, PARQUET

CHECKS = {"test": "7cb3f679e735abdeeb37bba176042f5f0b0a62e4c4cf69884cfacf78c855ae16",
          "train": "2b5ee0ce1caf754c8d164eeba467039d17a8e8b41ad7a791262869d7470826fb"}
PATTERNS = [
    r"首先|起初|最初|最早|最先|原本|最开始|后来|原来",
    r"相对|相比|相似|相反|对应|比较|不同|类似|区别",
    r"第[一二三\d]+[位名个]|首位|首个|首名|首次",
    r"喜欢|最常|现今|现任|目前|通常|一般|大多|经常|最著名|最为",
]


@lru_cache(maxsize=11)
def boundary_split(version=6):
    docs, cases, _ = _sample(version)
    return docs, cases


@lru_cache(maxsize=11)
def _sample(version):
    if version not in range(6, 17):
        raise ValueError(version)
    validation = duckdb.read_parquet(str(PARQUET)).fetchall()
    blocked = {canonical(r[1]) for r in validation}
    seen = {canonical(r[2]) for r in validation}
    previous = set()
    for prior in range(6, version):
        docs, cases, donors = _sample(prior)
        blocked.update(map(canonical, docs))
        seen.update(canonical(q) for _, q, _, _ in cases)
        previous.update(key for key, *_ in cases)
        # 同时排除人工替换题借用名称的来源。
        blocked.update(donors)
    pool = []
    for part, digest in CHECKS.items():
        path = DATA / f"cmrc2018-{part}.parquet"
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError("Check public split digest")
        rows = duckdb.read_parquet(str(path)).fetchall()
        blocked.update(canonical(t) for k, t, _, _ in rows if part+"-"+k in previous)
        salt = "cmrc-boundary" if version == 6 else f"cmrc-boundary-{version}"
        for key, text, q, answers in sorted(rows, key=lambda r: fingerprint((salt, r[0]))):
            labels = [canonical(a) for a in answers["text"] if canonical(a)]
            if canonical(text) in blocked or canonical(q) in seen or not any(a in canonical(text) for a in labels):
                continue
            pool.append((part+"-"+key, text, q, labels))

    def take(pattern, count, exclude=()):
        chosen = []
        for key, text, q, labels in pool:
            if not re.search(pattern, q) or canonical(text) in blocked or canonical(q) in seen:
                continue
            if any(a in t for a in labels for t in exclude):
                continue
            chosen.append((key, text, q))
            blocked.add(canonical(text))
            seen.add(canonical(q))
            if len(chosen) == count:
                return chosen
        raise ValueError("Not enough disjoint examples")

    if version in (13, 14, 15, 16):
        return hard_pairs(pool, take, blocked, seen)
    swapped = []
    donors = set()
    if version == 11:
        # 用库外条目中的真实专名替换问句开头的同类名称。只按文字条件配对。
        heads = []
        for key, t, q, _ in pool:
            head = re.match(r"^([\u4e00-\u9fff]{3,12}?)(?=[（(，,]|是)", t)
            if head and q.startswith(head[1]) and len(q) > len(head[1])+4:
                heads.append((key, t, q, head[1]))
        positives = []
        for key, t, q, name in heads:
            if canonical(t) in blocked or canonical(q) in seen:
                continue
            suffix = re.search(r"大学|中学|车站|公园|教堂|公司|[站县市区乡镇村山岛河湖寺宫塔鱼鲷龙鸟属科队国省]$", name)
            if not suffix or not name.endswith(suffix[0]):
                continue
            for _, other, _, replacement in heads:
                if (not replacement.endswith(suffix[0]) or name in replacement or replacement in name
                        or canonical(other) in blocked or any(replacement in row[1] for row in positives)
                        or replacement in t or any(alias in t for _, _, alias in swapped)):
                    continue
                altered = q.replace(name, replacement)
                if canonical(altered) in seen:
                    continue
                positives.append((key, t, q))
                swapped.append(("swap-"+key, altered, replacement))
                donors.add(canonical(other))
                blocked.update([canonical(t),canonical(other)])
                seen.update([canonical(q), canonical(altered)])
                break
            if len(swapped) == 30:
                break
        if len(swapped) != 30:
            raise ValueError(f"Only {len(swapped)} pairs")
        pool = [row for row in pool if all(alias not in row[1] for _, _, alias in swapped)]
        positives += take(".", 30)
    elif version == 12:
        positives = take(".", 60)
    else:
        positives = [row for pattern in PATTERNS for row in take(pattern, 15)]
    docs = [r[1] for r in positives + take(".", 68)]
    cases = [(k, q, str(i), "positive") for i, (k, _, q) in enumerate(positives)]
    corpus = [canonical(d) for d in docs]
    if version >= 8:
        # 固定前 30 道普通缺证据题，再按连续双字重合比例选取困难负例。
        if swapped:
            cases += [(k, q, None, "swap") for k, q, _ in swapped]
            assert all(alias not in t for _, _, alias in swapped for t in corpus)
        elif version != 12:
            cases += [(k, q, None, "negative") for k, _, q in take(".", 30, corpus)]
        def pairs(text):
            return set(zip(text, text[1:]))
        vocab = list(map(pairs, corpus))
        def overlap(row):
            tokens = pairs(canonical(row[2]))
            return max(len(tokens & words) for words in vocab) / max(1, len(tokens))
        pool.sort(key=overlap, reverse=True)
        cases += [(k, q, None, "overlap") for k, _, q in take(".", 60 if version == 12 else 30, corpus)]
    else:
        cases += [(k, q, None, "negative") for k, _, q in take("|".join(PATTERNS), 60, corpus)]
    assert len({k for k, *_ in cases}) == 120
    return docs, cases, donors


def hard_pairs(pool, take, blocked, seen):
    """每个自然负例配一篇库内干扰文段。只使用字面重合度，不读取排序。"""
    from collections import Counter, defaultdict
    positives = take(".", 60)
    docs = [t for _, t, _ in positives + take(".", 8)]
    cases = [(k, q, str(i), "positive") for i, (k, _, q) in enumerate(positives)]
    corpus = list(map(canonical, docs))
    candidates = {canonical(t): t for _,t,_,_ in pool if canonical(t) not in blocked}
    index = defaultdict(list)
    def pairs(t):
        return set(zip(t,t[1:]))
    for text in candidates:
        for gram in pairs(text):
            index[gram].append(text)
    options = []
    for key,t,q,labels in pool:
        source = canonical(t)
        grams = pairs(canonical(q))
        if source in blocked or len(grams)<5 or any(a in d for a in labels for d in corpus):
            continue
        counts = Counter(d for gram in sorted(grams) for d in index[gram] if d != source)
        for d,n in counts.most_common(6):
            if not any(a in d for a in labels):
                options.append((n/len(grams),key,source,q,labels,d))
    excluded = set()
    for _,key,source,q,labels,d in sorted(options, key=lambda o:-o[0]):
        if source in blocked or d in blocked or canonical(q) in seen:
            continue
        if any(a in d for a in excluded) or any(a in t for a in labels for t in corpus):
            continue
        docs.append(candidates[d])
        corpus.append(d)
        excluded.update(labels)
        blocked.update([source,d])
        seen.add(canonical(q))
        cases.append((key,q,None,"overlap"))
        if len(cases)==120:
            return docs,cases,set()
    raise ValueError("Insufficient disjoint natural pairs")


if __name__ == "__main__":
    download_validation()
    for part, digest in CHECKS.items():
        fetch(DATASET + f"/data/{part}-00000-of-00001.parquet", DATA / f"cmrc2018-{part}.parquet", digest)
    print(fingerprint(boundary_split()))

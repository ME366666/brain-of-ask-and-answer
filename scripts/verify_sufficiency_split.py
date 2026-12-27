"""复核抽样隔离、自然负例的答案排除条件和问题连续双字覆盖率。"""
from statistics import mean
import duckdb

from scripts.boundary_split import _sample, canonical, CHECKS, PARQUET, DATA


def verify():
    raw = {}
    for part in CHECKS:
        path = DATA / f"cmrc2018-{part}.parquet"
        for key, text, question, answers in duckdb.read_parquet(str(path)).fetchall():
            raw[f"{part}-{key}"] = (canonical(text), question, answers["text"])
    previous = duckdb.read_parquet(str(PARQUET)).fetchall()
    blocked = {canonical(r[1]) for r in previous}
    asked = {canonical(r[2]) for r in previous}
    for version in range(6, 17):
        docs, cases, donors = _sample(version)
        texts = set(map(canonical,docs))
        sources = texts | {raw[k][0] for k,*_ in cases if k in raw} | donors
        questions = {canonical(q) for _,q,*_ in cases}
        if len(questions) != 120 or sources & blocked or questions & asked:
            raise ValueError(f"Repeated source or question in v{version}")
        blocked.update(sources)
        asked.update(questions)
        if version < 12:
            continue
        def pairs(t):
            return set(zip(t,t[1:]))
        vocab = list(map(pairs,texts))
        scores = []
        for k,q,gold,group in cases:
            source, original, answers = raw[k]
            if q != original:
                raise ValueError(f"Altered question {k}")
            if gold is not None:
                if canonical(docs[int(gold)]) != source:
                    raise ValueError(f"Incorrect positive {k}")
                continue
            if group != "overlap" or source in texts or any(
                    canonical(a) in t for a in answers if canonical(a) for t in texts):
                raise ValueError(f"Incorrect negative {k}")
            grams = pairs(canonical(q))
            scores.append(max(len(grams & entry) for entry in vocab) / max(1,len(grams)))
        if len(scores) != 60 or len(sources) != 188:
            raise ValueError(f"Wrong sample size in v{version}")
        print(f"v{version} no duplicates, {len(scores)} natural negatives, "
              f"min={min(scores):.4f}, mean={mean(scores):.4f}")


if __name__ == "__main__":
    verify()

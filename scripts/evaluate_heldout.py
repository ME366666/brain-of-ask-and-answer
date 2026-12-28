"""固定样本、相同文段和相同问题，逐一比较三种首轮检索策略。"""
import hashlib
import json
import os
from time import perf_counter

if __name__ == "__main__":
    os.environ.update(RETRIEVAL_ENGINE="bge", GENERATION_MODE="extract", HYDE_MODE="off",
                      SEARCH_MODE="local", VECTOR_STORE="sqlite")

from backend.app import config, retrieval
from backend.app.ai import hyde, local
from backend.app.schemas import Chunk, SearchIn
from scripts.heldout import sample
from scripts.heldout_report import render

SPLIT = "a22725dd1e51395db175af4a6a30be81ac5cadcdb3fe705618046918c5f57a1a"


def trial(req, docs, hint, legacy=False):
    hits = local.search(req, docs, hypothesis=hint)
    fused = retrieval.rrf(hits)
    picks = local.rank_candidates(req.query, fused, hits=None if legacy else hits)
    return {"rrf": [c.chunk_id for c in fused], "selected": picks[0].chunk_id if picks else None}


def metrics(rows, arm):
    positive = [r for r in rows if r["gold"] is not None]
    negative = [r for r in rows if r["gold"] is None]
    correct = sum(r[arm]["selected"] == r["gold"] for r in positive)
    rejected = sum(r[arm]["selected"] is None for r in negative)
    return dict(hit_at_5=sum(r["gold"] in r[arm]["rrf"][:5] for r in positive),
                top1=correct, correct_rejections=rejected, total_correct=correct+rejected,
                false_filter=sum(r["gold"] in r[arm]["rrf"] and r[arm]["selected"] is None
                                 for r in positive),
                wrong_source=sum(r[arm]["selected"] not in (None, r["gold"]) for r in positive))


def main():
    texts, cases = sample()
    if hashlib.sha256(json.dumps(cases).encode()).hexdigest() != SPLIT:
        raise ValueError("Split changed")
    docs = [Chunk(tenant_id="holdout", kb_id="cmrc", doc_id=str(i), chunk_id=str(i),
                  text=text, title="资料", location="正文") for i, text in enumerate(texts)]
    rows = []
    path = config.ROOT / "data/cmrc-report.json"
    for i, (key, question, gold) in enumerate(cases, 1):
        req = SearchIn(request_id=key, tenant_id="holdout", kb_id="cmrc", user_id="trial", query=question)
        start = perf_counter()
        hint = hyde.hypothesis(question)
        generation_ms = round(1000 * (perf_counter()-start))
        rows.append(dict(id=key, gold=gold, generated=bool(hint), generation_ms=generation_ms,
                         old=trial(req, docs, "", legacy=True), fixed=trial(req, docs, ""),
                         hyde=trial(req, docs, hint)))
        if i % 5 == 0:
            print(i, "/", len(cases), flush=True)
    summary = {arm: metrics(rows, arm) for arm in ("old", "fixed", "hyde")}
    output = dict(split=SPLIT, positives=60, negatives=20, generated=sum(r["generated"] for r in rows),
                  mean_generation_ms=sum(r["generation_ms"] for r in rows)/len(rows),
                  summary=summary, records=rows)
    path.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf8")
    render(output)
    print(summary, path)


if __name__ == "__main__":
    main()

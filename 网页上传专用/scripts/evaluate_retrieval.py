"""仅用仓库内脱敏样本验证 B 的检索链路，不访问用户语料或外部模型。"""
import csv
import json
import os
from pathlib import Path

if __name__ == "__main__":
    os.environ.update(GENERATION_MODE="extract", SEARCH_MODE="local", VECTOR_STORE="sqlite")

from backend.app import config, retrieval
from backend.app.ai import local
from backend.app.ai.queries import variants, scenario
from backend.app.schemas import SearchIn


def benchmark(extra=False):
    # 更换所有编号，防止评测无意中依赖 mock 的主题编号表。
    docs = [c.model_copy(update={"tenant_id": "benchmark", "doc_id": "trial-" + c.doc_id, "chunk_id": f"part-{i:03}"})
            for i, c in enumerate(local.CORPUS, 1)]
    gold = {(c.kb_id, c.chunk_id): d for c, d in zip(local.CORPUS, docs)}
    with (config.ROOT / "tests/cases.csv").open(encoding="utf-8-sig") as file:
        cases = [(r["kb"], r["question"], r["chunk"]) for r in csv.DictReader(file)
                 if r["status"] == "answered"]
    cases += [("hr", "年假申请", "hr-17"), ("hr", "年假怎么请", "hr-17"),
              ("hr", "刚入职想休年假，怎么办？", "hr-17")]
    if extra:
        with (config.ROOT / "tests/retrieval_extra.csv").open(encoding="utf8") as file:
            cases = [("hr", r["question"], r["chunk"]) for r in csv.DictReader(file)]
    records = []
    for i, (kb, question, target) in enumerate(cases, 1):
        req = SearchIn(request_id=f"trial-{i}", tenant_id="benchmark", user_id="alice",
                       kb_id=kb, query=question)
        hits = retrieval.validate_hits(req, local.search(req, docs))
        channels = {"bm25": hits.bm25, "vector": hits.vector,
                    "rrf": retrieval.rrf(hits), "rerank": retrieval.rerank(question, hits)}
        expected = gold.get((kb, target))
        if target and expected is None:
            raise ValueError(target)
        ranks = {name: next((j for j, c in enumerate(items, 1)
                             if expected and (c.doc_id, c.chunk_id) == (expected.doc_id, expected.chunk_id)), None)
                 for name, items in channels.items()}
        records.append(dict(question=question, kb=kb, target=expected.chunk_id if expected else None,
                            planned_queries=variants(question), vector_hint=scenario(question),
                            ranks=ranks, bm25=hits.bm25, vector=hits.vector,
                            fused=[(c.doc_id, c.chunk_id) for c in channels["rrf"]],
                            selected=channels["rerank"]))
    positives = [r for r in records if r["target"]]
    negatives = [r for r in records if not r["target"]]
    metrics = {"cases": len(records), "positive": len(positives), "negative": len(negatives),
               "correct_rejections": sum(not r["selected"] for r in negatives)}
    for name, k in [("bm25", 5), ("vector", 5), ("rrf", 5), ("rerank", 1)]:
        ranks = [r["ranks"][name] for r in positives]
        metrics[f"{name}_hits@{k}"] = sum(r is not None and r <= k for r in ranks)
        metrics[f"{name}_mrr@{k}"] = round(sum(1/r for r in ranks if r and r <= k)/max(len(ranks), 1), 4)
    return {"engine": config.RETRIEVAL_ENGINE, "metrics": metrics, "records": records}


if __name__ == "__main__":
    for extra in [False, True]:
        report = benchmark(extra)
        suffix = "-extra" if extra else ""
        if config.RETRIEVAL_ENGINE == "bge":
            suffix += "-bge"
        path = Path(config.ROOT, "data", f"retrieval-report{suffix}.json")
        path.write_text(json.dumps(report, ensure_ascii=False, indent=2,
                                   default=lambda c: c.model_dump()), encoding="utf8")
        print(report["metrics"])
        for row in report["records"]:
            if (row["target"] and row["ranks"]["rerank"] != 1) or (not row["target"] and row["selected"]):
                print("Miss:", row["question"], row["ranks"], [c.chunk_id for c in row["selected"]])
        print(path)

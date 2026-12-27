"""仅对旧版选出的文段拟合。2–5 拟合，6–7 用作开发回归，禁止加载独立批次。"""
import os
import json
from pathlib import Path

import numpy as np

if __name__ == "__main__":
    os.environ.update(GENERATION_MODE="extract", SEARCH_MODE="local", RETRIEVAL_ENGINE="bge",
                      HYDE_MODE="off", VECTOR_STORE="sqlite")

from backend.app.ai import relevance, semantic_gate
from backend.app.schemas import Chunk
from scripts.entity_split import split, fingerprint
from scripts.boundary_split import boundary_split
from scripts.entity_candidates import CACHE


def examples(v):
    texts, cases = split(v) if v < 6 else boundary_split(v)
    cache = json.loads(CACHE.with_name(f"entity-v{v}-ranks.json").read_text(encoding="utf8"))
    if cache["split"] != fingerprint((texts, cases)):
        raise ValueError("Invalid ranking cache")
    docs = [Chunk(tenant_id="holdout", kb_id=f"cmrc{v}", doc_id=str(i), chunk_id=str(i),
                  text=t, title="资料", location="正文") for i, t in enumerate(texts)]
    for (key, q, gold, _), row in zip(cases, cache["rows"], strict=True):
        if key != row["id"]:
            raise ValueError(key)
        streams = [[(j, j) for j in row[s]] for s in ("bm25", "vector")]
        chosen, audit = semantic_gate.decide(q, [docs[int(j)] for j in row["ranked"]], 1, *streams)
        if audit.reason == "model_error":
            raise RuntimeError("Model failure")
        if chosen:
            features = relevance.measure(q, chosen[0], *streams)
            yield [v, key, q, int(chosen[0].chunk_id == gold), features.vector(), features.missing]


def fit(rows):
    x = np.array([r[4] for r in rows])
    y = np.array([r[3] for r in rows])
    beta = np.zeros(x.shape[1])
    penalty = np.diag([0.] + [.25]*(len(beta)-1))
    for _ in range(40):
        p = 1/(1+np.exp(-x@beta))
        step = np.linalg.solve(x.T @ ((p*(1-p))[:, None]*x) + penalty,
                               x.T @ (p-y) + penalty@beta)
        beta -= step
        if np.linalg.norm(step) < 1e-9:
            break
    return beta


if __name__ == "__main__":
    rows = []
    for v in range(2, 8):
        rows.extend(examples(v))
        print(v, len(rows), flush=True)
    print(fit([r for r in rows if r[0] <= 5]).tolist())
    CACHE.with_name("calibration-dev.json").write_text(json.dumps(rows, ensure_ascii=False), encoding="utf8")

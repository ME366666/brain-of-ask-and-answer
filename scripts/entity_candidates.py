"""先记录冻结版本的召回和精排顺序。后置判断只接收这些候选，不读取答案。"""
import json
import os

if __name__ == "__main__":
    os.environ.update(GENERATION_MODE="extract", RETRIEVAL_ENGINE="bge", SEARCH_MODE="local",
                      VECTOR_STORE="sqlite", HYDE_MODE="off")

from backend.app import config, retrieval
from backend.app.ai import local
from backend.app.schemas import Chunk, SearchIn
from scripts.entity_split import fingerprint, split

VERSION = int(os.getenv("CMRC_BATCH", "4"))
LOCK = {2: "3da7c991500ce5b890e3b95d08db6481c64e5c6d9ae692b16d7c96f2ead6b92d",
        8: "f776dcf8802deb55f1b4f775dd1a65cfcd125e0c4a2711b781afcb40506dfd7a",
        9: "6ef2fb6db180fdf5fb24f66606e85c2c674effa24a8a51a94a8698e8f810eb9e",
        10: "ec4c218e4d30aaf260e60001d951a0bcf839e4aa9d48bf3aede0816de004c964",
        11: "50c2f378fb9e945db3fc6837e8345dfcf5f2b8d81267da82ce62942025632aeb",
        12: "00c4b10dc3298b40a0e5455b2ddf790ce27ead029b569404227e59b3ec524d74",
        13: "7500c6ac8fe1d61215493edc717cb5548b3cd59fa92c00d1397d7d3e95e01702",
        14: "8652533841edcc786bf24fdfb7b39e4d1d1fbc75f2d608cb2a5736bd90185508",
        15: "998c9904773d01833e2de8380e75f8db4346e6733604215d984bd061ccfa9fee",
        16: "4ce6a10ff3a4e113ce06afa7dec76626470e34f2bfec6212eb2945c0c63142a7",
        7: "dd0fa85c92be26ab9e295e24f7325880d6d8124964e163dba879afa4d5becb1e",
        3: "7d069e050f1dc7ffcad4b41209f3dee8872de84d1a67d84412fab8b09a8bbaa8",
        4: "657705d0813dcbe4c609fb2f5ded1082117494ab6ae1a4338c06435ce0a7d40e",
        5: "3610a0fb22531bb5a5f06fe72d425d8fc98a51fbb376a8838f881eb3f9174f7f",
        6: "da96ee700fcdf3225fc6e43d7e344c285c2b4e69a6e628a8c93f73d82bd2a59e"}[VERSION]
CACHE = config.ROOT / f"data/entity-v{VERSION}-ranks.json"


def inputs():
    if VERSION in range(6,17):
        from scripts.boundary_split import boundary_split
        texts, cases = boundary_split(VERSION)
    else:
        texts, cases = split(VERSION)
    if fingerprint((texts, cases)) != LOCK:
        raise ValueError("Unexpected CMRC split")
    docs = [Chunk(tenant_id="holdout", kb_id=f"cmrc{VERSION}", doc_id=str(i), chunk_id=str(i),
                  text=text, title="资料", location="正文") for i, text in enumerate(texts)]
    return docs, cases


def rank(key, question, docs):
    req = SearchIn(request_id=key, tenant_id="holdout", kb_id=f"cmrc{VERSION}", user_id="tester", query=question)
    hits = retrieval.validate_hits(req, local.search(req, docs))
    fused = retrieval.rrf(hits)
    ordered = local.rank_candidates(question, fused, hits=hits)
    return dict(id=key, bm25=[c.chunk_id for c in hits.bm25], vector=[c.chunk_id for c in hits.vector],
                fused=[c.chunk_id for c in fused], ranked=[c.chunk_id for c in ordered])


def main():
    docs, cases = inputs()
    rows = []
    for key, question, _, _ in cases:
        rows.append(rank(key, question, docs))
        if len(rows) % 10 == 0:
            print(len(rows), "/", len(cases), flush=True)
    CACHE.write_text(json.dumps(dict(split=LOCK, rows=rows)), encoding="utf8")


if __name__ == "__main__":
    main()

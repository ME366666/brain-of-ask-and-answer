"""历史批次的第一候选及上版证据。独立评估批次不在拟合范围内。"""
from dataclasses import asdict
import json
from scripts.boundary_split import boundary_split, DATA, fingerprint
from scripts.entity_split import split
from backend.app.ai import reader


def examples(v):
    if v not in range(2,16):
        raise ValueError("Outside development set")
    docs,cases = split(v) if v < 6 else boundary_split(v)
    cache = json.loads((DATA/f"entity-v{v}-ranks.json").read_text(encoding="utf8"))
    report = json.loads((DATA/f"sufficiency-v{v}.json").read_text(encoding="utf8"))
    if cache["split"] != fingerprint((docs,cases)) or cache["split"] != report["split"]:
        raise ValueError("Unexpected split")
    for (key,q,gold,_),r,rank in zip(cases,report["records"],cache["rows"],strict=True):
        if not (key == r["id"] == rank["id"]):
            raise ValueError(key)
        top = r["new"] or (rank["ranked"] or rank["fused"])[0]
        yield dict(v=v,key=key,question=q,doc=docs[int(top)],target=int(top==gold),
                   kept=r["new"] is not None,ranked=bool(rank["ranked"]),
                   ranks=[stream.index(top)+1 if top in stream else 0
                          for stream in (rank["bm25"],rank["vector"])])


if __name__ == "__main__":
    for v in [15,13,14,11,12,8,9,10,2,3,4,5,6,7]:
        path = DATA/f"reader-dev-{v}.json"
        rows = []
        for row in examples(v):
            if not row["ranked"] and not row["target"]:
                continue
            row["reading"] = asdict(reader.read(row["question"],row["doc"]))
            rows.append(row)
        path.write_text(json.dumps(rows,ensure_ascii=False),encoding="utf8")
        print(v,len(rows),flush=True)

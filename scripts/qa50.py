"""在同一组 50 条脱敏语料上跑固定模拟与本地检索。禁用外部服务。"""
import argparse
import csv
import json
import os
from pathlib import Path
from secrets import token_urlsafe
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
GOLD = ROOT / "tests/qa50.csv"


def cases():
    with GOLD.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    corpus = json.loads((ROOT / "mock/chunks.json").read_text(encoding="utf8"))
    sources = {(c["kb_id"], c["doc_id"], c["chunk_id"]): c for c in corpus}
    if len({(r["kb"], r["question"]) for r in rows}) != 50 or len(rows) != 50:
        raise ValueError("Expected 50 distinct (kb, question) pairs")
    for i, row in enumerate(rows, 1):
        if row["id"] != f"E{i:02}" or not row["question"] or not row["reference"]:
            raise ValueError(f"Invalid case {i}")
        if row["status"] == "answered":
            source = sources[row["kb"], row["doc_id"], row["chunk_id"]]
            if (not row["evidence"] or row["evidence"] not in source["text"]
                    or any(row[k] != source[k] for k in ("location", "title"))):
                raise ValueError(f"Evidence mismatch {i}")
        elif (row["status"] != "refused" or not row["refusal_reason"]
              or any(row[k] for k in ("doc_id", "chunk_id", "evidence", "location", "title"))):
            raise ValueError(f"Invalid refusal {i}")
    return rows


def run(output: Path):
    from fastapi.testclient import TestClient
    token = token_urlsafe()
    os.environ.update(GENERATION_MODE="extract", SEARCH_MODE="local", RETRIEVAL_ENGINE="baseline",
                      DB_URL="sqlite://:memory:", VECTOR_STORE="sqlite", HYDE_MODE="off",
                      EVALUATION_TOKEN=token, EVALUATION_KBS="fixture,hr")
    from backend.app import config
    from backend.app.main import app
    from backend.app.ai.mock_search import CORPUS
    from scripts.audit_export import checked_result
    sources = {(c.kb_id, c.doc_id, c.chunk_id): c.text for c in CORPUS}

    rows = cases()
    if (config.GENERATION, config.DB_URL, config.RETRIEVAL_ENGINE) != (
            "extract", "sqlite://:memory:", "baseline"):
        raise RuntimeError("Run as a separate process with python -m scripts.qa50")
    if output.resolve().parent != (ROOT / "data").resolve() or output.suffix != ".jsonl":
        raise ValueError("Use data/<new-name>.jsonl")
    if output.exists():
        raise FileExistsError(output)
    results = []
    with TemporaryDirectory() as temp:
        # 指向独立的空路径，使 local 只使用仓库样本。不会修改真实 data/chunks.json。
        config.LOCAL_CORPUS = Path(temp) / "unused.json"
        with TestClient(app, headers={"Authorization": "Bearer " + token}) as client:
            for mode in ("mock", "local"):
                config.MODE = mode
                for row in rows:
                    body = {"question": row["question"], "kb_id": row["kb"], "top_k": 5}
                    reply = client.post("/api/evaluation/query", json=body)
                    reply.raise_for_status()
                    result = checked_result(reply.json(), body, sources)
                    if result["search"] != mode or result["generation"] != "extract":
                        raise RuntimeError("Unexpected evaluation settings")
                    results.append({"id": row["id"], "result": result})
                print(mode, len(rows))
    with output.open("x", encoding="utf8") as f:
        for data in results:
            print(json.dumps(data, ensure_ascii=False), file=f)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("output", type=Path)
    run(cli.parse_args().output)

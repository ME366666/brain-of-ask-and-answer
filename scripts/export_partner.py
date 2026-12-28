"""Export only repository teaching fixtures, never runtime documents or secrets."""
import csv
import json
import os
import secrets
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED


def main():
    secret = secrets.token_hex(32)
    os.environ.update(EVALUATION_TOKEN=secret, EVALUATION_KBS="hr,fixture", SEARCH_MODE="local",
                      RETRIEVAL_ENGINE="baseline", GENERATION_MODE="extract", DB_URL="sqlite://:memory:")
    from fastapi.testclient import TestClient
    from backend.app import config
    from backend.app.main import app
    from backend.app.ai.mock_search import CORPUS
    from backend.app.schemas import EvaluationOut

    root = config.ROOT
    config.LOCAL_CORPUS = root / "mock/chunks.json"
    config.RETRIEVAL_ENGINE = "baseline"
    route = "/api/evaluation/query"
    schema = app.openapi()
    schema["paths"] = {route: schema["paths"][route]}
    docs = {(c.kb_id, c.doc_id, c.chunk_id) for c in CORPUS}
    cases, runs = [], []
    with TestClient(app, headers={"Authorization": "Bearer " + secret}) as client:
        def record(key, body):
            res = client.post(route, json=body)
            res.raise_for_status()
            output = EvaluationOut.model_validate(res.json()).model_dump()
            runs.append(dict(id=key, request=body, response=output))

        with (root / "tests/qa50.csv").open(encoding="utf-8-sig") as src:
            for r in csv.DictReader(src):
                body = dict(kb_id=r["kb"], question=r["question"], top_k=5)
                refs = []
                if r["chunk_id"]:
                    assert (r["kb"], r["doc_id"], r["chunk_id"]) in docs, r["id"]
                    refs.append(dict(doc_id=r["doc_id"], chunk_id=r["chunk_id"]))
                cases.append(dict(id=r["id"], **body, ground_truth=r["reference"],
                                  expected_status=r["status"], reference_chunk_ids=[x["chunk_id"] for x in refs],
                                  references=refs))
                record(r["id"], body)
        for k in (1, 3, 5):
            for enabled in (True, False):
                record("E01", dict(kb_id="hr", question=cases[0]["question"], top_k=k, rerank_enabled=enabled))
        record("followup", dict(kb_id="hr", previous_question="试用期员工如何申请年假？",
                                question="他们要提前几天申请？", top_k=5))
        record("timeout", dict(kb_id="hr", question="模拟超时", top_k=5))
    folder = root / "data"
    folder.mkdir(exist_ok=True)
    with ZipFile(folder / "T7-3-handoff.zip", "w", ZIP_DEFLATED) as z:
        for name, items in [("gold.jsonl", cases), ("runs.jsonl", runs)]:
            z.writestr(name, "".join(json.dumps(x, ensure_ascii=False)+"\n" for x in items))
        z.writestr("openapi.json", json.dumps(schema, ensure_ascii=False, indent=2))
        z.write(root / "docs/quality-handoff.md", "README.md")
        z.write(root / "scripts/replay_evaluation.py", "replay.py")
    print(len(cases), "cases,", len(runs), "responses")


if __name__ == "__main__":
    main()

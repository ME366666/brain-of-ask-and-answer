"""离线复现实验。只在本机运行，输出逐行 JSON，拒绝覆盖旧结果。"""
import argparse
import csv
import os
from pathlib import Path
from secrets import token_urlsafe

from fastapi.testclient import TestClient


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="data/ 下未使用过的 .jsonl 文件")
    parser.add_argument("--cases", type=Path, default=Path("tests/cases.csv"))
    parser.add_argument("--top-k", type=int, choices=range(1, 21), default=5)
    args = parser.parse_args()
    output = args.output.resolve()
    if output.parent != Path("data").resolve() or output.suffix != ".jsonl":
        parser.error("Use data/<name>.jsonl")
    token = token_urlsafe()
    os.environ.update(GENERATION_MODE="extract", DB_URL="sqlite://:memory:",
                      SEARCH_MODE="local", EVALUATION_TOKEN=token, EVALUATION_KBS="fixture,hr")
    from backend.app.main import app
    with args.cases.open(encoding="utf-8-sig", newline="") as src:
        rows = list(csv.DictReader(src))
    results = []
    with TestClient(app, headers={"Authorization": "Bearer " + token}) as client:
        for i, row in enumerate(rows, 1):
            r = client.post("/api/evaluation/query", json={
                "kb_id": row["kb"], "question": row["question"], "top_k": args.top_k})
            r.raise_for_status()
            results.append(r.text)
            print(i, r.json()["status"])
    with output.open("x", encoding="utf-8") as f:
        f.write("\n".join(results) + "\n")
    print("Exported", len(results), "cases")


if __name__ == "__main__":
    main()

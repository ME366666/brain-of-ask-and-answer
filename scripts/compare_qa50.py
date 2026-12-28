"""Compare local fixture runs. No model service or backend is required."""
import argparse
import asyncio
import csv
import json
import re
from pathlib import Path

from scripts.qa50 import cases
from scripts.score_qa50 import score, summarize


async def compare(inputs, output):
    labels = [name for name, _ in inputs]
    if (len(set(labels)) != len(labels) or len(labels) < 2 or
            any(not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,39}", s) for s in labels)):
        raise ValueError("Use at least two distinct alphanumeric run labels")
    reports = []
    for name, file in inputs:
        batch = await score(Path(file))
        reports.append({r["id"]: r for r in batch if r["mode"] == "local"})
        print(name, json.dumps(next(r for r in summarize(batch) if r["mode"] == "local")))
    with output.open("x", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(["id", "kb", "question", "expected", "reference_chunk", *labels])
        for case in cases():
            statuses = []
            for report in reports:
                row = report[case["id"]]
                if row["passed"]:
                    state = "通过"
                elif row["actual"] == "refused":
                    state = "误拒"
                elif row["actual"] == "answered":
                    state = "误答" if case["status"] == "refused" else "证据不符"
                else:
                    state = row["actual"]
                statuses.append(state)
            writer.writerow([case["id"], case["kb"], case["question"], case["status"],
                             case["chunk_id"], *statuses])


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--run", nargs=2, metavar=("LABEL", "JSONL"), action="append", required=True)
    cli.add_argument("--csv", type=Path, required=True)
    args = cli.parse_args()
    asyncio.run(compare(args.run, args.csv))

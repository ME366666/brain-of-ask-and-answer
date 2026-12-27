"""RAGAS 专用虚拟环境，不导入后端。只处理内置 50 题的两个固定批次。"""
import argparse
import asyncio
import csv
import json
import math
import os
from pathlib import Path
from statistics import mean

os.environ.update(RAGAS_DO_NOT_TRACK="true", HF_HUB_OFFLINE="1", LANGCHAIN_TRACING_V2="false",
                  LANGSMITH_TRACING="false")
from ragas import SingleTurnSample
from ragas.metrics import IDBasedContextPrecision, IDBasedContextRecall, NonLLMStringSimilarity

from scripts.qa50 import cases, ROOT


def key(chunk):
    return chunk["doc_id"] + "/" + chunk["chunk_id"]


def validated(path):
    gold = {row["id"]: row for row in cases()}
    corpus = json.loads((ROOT / "mock/chunks.json").read_text(encoding="utf8"))
    sources = {(item["kb_id"], key(item)): item["text"] for item in corpus}
    expected = {(mode, i) for mode in ("mock", "local") for i in gold}
    for line in path.read_text(encoding="utf8").splitlines():
        item = json.loads(line)
        row, answer = gold[item["id"]], item["result"]
        pair = (answer["search"], row["id"])
        if pair not in expected or (row["kb"], row["question"], "extract", 5) != (
                answer["kb_id"], answer["question"], answer["generation"], answer["top_k"]):
            raise ValueError("Unexpected input or duplicate case")
        expected.remove(pair)
        if not answer["attempts"] or any(
                len(attempt["retrieved"]) > 5 for attempt in answer["attempts"]):
            raise ValueError("Invalid retrieval trace")
        for attempt in answer["attempts"]:
            for hit in attempt["retrieved"]:
                if (row["kb"], key(hit)) not in sources:
                    raise ValueError("Unexpected candidate")
            for chunk in attempt["contexts"] + answer["citations"]:
                if sources[row["kb"], key(chunk)] != chunk["text"]:
                    raise ValueError("Unknown or modified source")
        if answer["status"] == "answered":
            extract = "\n".join(f"{c['text']} [{j}]" for j, c in enumerate(answer["citations"], 1))
            if not extract or extract != answer["answer"]:
                raise ValueError("Not a verified extract")
        elif answer["citations"]:
            raise ValueError("Unexpected citation")
        yield row, answer
    if expected:
        raise ValueError("Incomplete benchmark")


def average(rows, field):
    values = [r[field] for r in rows if r[field] is not None]
    return round(mean(values), 4) if values else None


async def score(path):
    precision, recall = IDBasedContextPrecision(), IDBasedContextRecall()
    similarity = NonLLMStringSimilarity()
    records = []
    for gold, answer in validated(path):
        answered = answer["status"] == "answered"
        positive = gold["status"] == "answered"
        hits = [key(h) for h in answer["attempts"][0]["retrieved"]]
        citations = [key(c) for c in answer["citations"]]
        sample = SingleTurnSample(user_input=gold["question"], response=answer["answer"],
                                  reference=gold["reference"], retrieved_context_ids=hits,
                                  reference_context_ids=[key(gold)] if positive else [])
        correct = (answered and citations == [key(gold)] and gold["evidence"] in answer["answer"]
                   if positive else answer["status"] == "refused" and not citations)
        records.append(dict(
            mode=answer["search"], id=gold["id"], expected=gold["status"], actual=answer["status"],
            passed=int(correct), source=";".join(citations), first_hits=";".join(hits),
            retries=answer["retries"], latency_ms=answer["latency_ms"],
            precision=(await precision.single_turn_ascore(sample) if hits else 0.0) if positive else None,
            recall=(await recall.single_turn_ascore(sample) if hits else 0.0) if positive else None,
            string_similarity=round(await similarity.single_turn_ascore(sample), 4)
            if answered and positive else None))
    return records


def summarize(records):
    for mode in ("mock", "local"):
        rows = [r for r in records if r["mode"] == mode]
        positive = [r for r in rows if r["expected"] == "answered"]
        negative = [r for r in rows if r["expected"] == "refused"]
        durations = sorted(r["latency_ms"] for r in rows)
        yield dict(mode=mode, total=len(rows), correct=sum(r["passed"] for r in positive),
                   refused_correct=sum(r["passed"] for r in negative),
                   errors=[r["id"] for r in rows if not r["passed"]],
                   precision=average(rows, "precision"), recall=average(rows, "recall"),
                   string_similarity=average(rows, "string_similarity"),
                   p95_ms=durations[math.ceil(.95 * len(rows))-1])


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("results", type=Path)
    cli.add_argument("--csv", type=Path, required=True)
    args = cli.parse_args()
    records = asyncio.run(score(args.results))
    with args.csv.open("x", encoding="utf-8-sig", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=list(records[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(records)
    print(json.dumps(list(summarize(records)), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

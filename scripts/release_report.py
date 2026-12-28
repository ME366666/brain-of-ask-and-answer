"""Compare QA50 runs, optionally using the output of scripts.judge_qa50."""
import argparse
import json
from pathlib import Path
from statistics import mean

from scripts.qa50 import cases

MODES = ("mock", "local")
METRICS = ("faithfulness", "answer_relevancy")


def index(rows, expected, key):
    result = {}
    for row in rows:
        pair = key(row)
        if pair not in expected or pair in result:
            raise ValueError("Unexpected or duplicate case")
        result[pair] = row
    if result.keys() != expected:
        raise ValueError("Incomplete batch")
    return result


def compare(rows, scores=None):
    gold = cases()
    pairs = {(m, g["id"]) for m in MODES for g in gold}
    runs = index(rows, pairs, lambda r: (r["result"]["search"], r["id"]))
    judges = None
    if scores is not None:
        judges = index(scores, pairs, lambda r: (r["mode"], r["id"]))
        if len({r["model"] for r in judges.values()}) != 1:
            raise ValueError("Mixed judge models")
    summary = {}
    for mode in MODES:
        errors = []
        refusals = correct = answered = 0
        for g in gold:
            pair = mode, g["id"]
            r = runs[pair]["result"]
            if (r["question"], r["kb_id"], r["top_k"], r["generation"]) != (
                    g["question"], g["kb"], 5, "extract"):
                raise ValueError("Different benchmark settings")
            if judges and judges[pair]["status"] != r["status"]:
                raise ValueError("Judge status mismatch")
            answered += r["status"] == "answered"
            if g["status"] == "refused":
                refusals += 1
                ok = r["status"] == "refused" and not r["citations"]
                correct += ok
            else:
                ok = r["status"] == "answered" and g["evidence"] in r["answer"] and any(
                    c["doc_id"] == g["doc_id"] and c["chunk_id"] == g["chunk_id"]
                    for c in r["citations"])
            if not ok:
                errors.append(g["id"])
        summary[mode] = dict(passed=len(gold)-len(errors), answered=answered,
                             refusal_accuracy=correct/refusals, errors=errors)
    if judges:
        for metric in METRICS:
            shared = []
            for g in gold:
                pair = [judges[m, g["id"]] for m in MODES]
                values = [r.get(metric) for r in pair]
                if any(v is not None and (type(v) not in (int, float) or not 0 <= v <= 1)
                       for v in values):
                    raise ValueError("Invalid metric")
                if all(r["status"] == "answered" for r in pair) and None not in values:
                    shared.append(values)
            summary[metric] = {"paired": len(shared), **{
                m: mean(v[i] for v in shared) if shared else None for i, m in enumerate(MODES)}}
    return summary


def read(path):
    return [json.loads(line) for line in path.read_text(encoding="utf8").splitlines()]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("--scores", type=Path)
    args = parser.parse_args()
    print(json.dumps(compare(read(args.input), read(args.scores) if args.scores else None), indent=2))

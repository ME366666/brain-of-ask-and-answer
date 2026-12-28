import pytest
from scripts.release_report import MODES, cases, compare


def test_paired_metrics_and_refusals():
    rows, scores = [], []
    for mode in MODES:
        for g in cases():
            answered = g["status"] == "answered"
            rows.append(dict(id=g["id"], result=dict(
                search=mode, question=g["question"], kb_id=g["kb"], top_k=5,
                generation="extract", status=g["status"], answer=g["reference"],
                citations=[g] if answered else [])))
            scores.append(dict(mode=mode, id=g["id"], model="test", status=g["status"],
                               faithfulness=1 if answered else None))
    scores[0]["faithfulness"] = None
    report = compare(rows, scores)
    assert report["local"]["refusal_accuracy"] == 1
    assert report["faithfulness"]["paired"] == report["mock"]["answered"] - 1
    assert report["answer_relevancy"]["local"] is None
    with pytest.raises(ValueError):
        compare(rows[:-1])
    with pytest.raises(ValueError):
        compare(rows, scores + scores[:1])
    scores[0]["faithfulness"] = float("nan")
    with pytest.raises(ValueError):
        compare(rows, scores)

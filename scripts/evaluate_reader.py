"""冻结首轮排序，逐题比较充分性检查与阅读器复核。"""
import csv
import json
import os
from pathlib import Path

if __name__ == "__main__":
    os.environ.update(GENERATION_MODE="extract", RETRIEVAL_ENGINE="bge", SEARCH_MODE="local",
                      VECTOR_STORE="sqlite", HYDE_MODE="off", ENTITY_REVIEW="neural",
                      ANSWERABILITY_REVIEW="on")
    os.environ.setdefault("CMRC_BATCH", "16")

from backend.app.ai import answerability, evidence, reader, relevance, semantic_gate, sufficiency, understanding
from scripts.entity_candidates import CACHE, LOCK, VERSION, inputs
from scripts.entity_split import fingerprint
from scripts.evaluate_entity import rate, summarize


def evaluate():
    docs, cases = inputs()
    cache = json.loads(CACHE.read_text(encoding="utf8"))
    if cache["split"] != LOCK:
        raise ValueError("Wrong split")
    rows = []
    for (key, q, gold, group), ranks in zip(cases, cache["rows"], strict=True):
        fused = ranks["fused"]
        if (key != ranks["id"] or set(fused) != set(ranks["bm25"] + ranks["vector"])
                or not set(ranks["ranked"]).issubset(fused)):
            raise ValueError(f"Invalid ranking cache for {key}")
        streams = [[(i, i) for i in ranks[s]] for s in ("bm25", "vector")]
        ranked = [docs[int(i)] for i in ranks["ranked"]]
        prior, reason = sufficiency.decide(q, ranked, 1, *streams)
        selected, audit = answerability.refine(q, prior, reason, ranked, *streams)
        if reason == "model_error" or audit.reason == "reader_error":
            raise RuntimeError(f"Model failure for {key}")
        old = prior[0].chunk_id if prior else None
        new = selected[0].chunk_id if selected else None
        span = audit.span
        rows.append(dict(id=key, question=q, group=group, gold=gold,
                         rank=fused.index(gold)+1 if gold in fused else None,
                         old=old, new=new, old_correct=old == gold, new_correct=new == gold,
                         baseline=reason, reason=audit.reason, probability=audit.probability,
                         margin=span.margin if span else None, start=span.start if span else None,
                         end=span.end if span else None))
    return rows


def report(rows):
    stats = summarize(rows)
    prefix = f"reader-v{VERSION}"
    root = CACHE.parent
    modules = (evidence, semantic_gate, understanding, relevance, sufficiency, reader, answerability)
    signature = fingerprint([Path(m.__file__).read_text(encoding="utf8") for m in modules]
                            + [answerability.load_weights()])
    title = "修正后回归" if VERSION == 16 else "开发回归"
    lines = [f"# 第 {VERSION} 批 · 阅读器{title}", "",
             "复用冻结的双路召回、融合与精排顺序。只比较首轮证据选择，未运行生成、改写和补查。",
             "", "|指标|充分性检查|增加阅读器|", "|---|---:|---:|"]
    for label, field, count in [("正例首选", "hits", stats["positive"]),
                                ("正确拒答", "reject", stats["negative"]),
                                ("总体正确", "total", len(rows))]:
        lines.append(f"|{label}|{rate(stats['old_'+field], count)}|{rate(stats['new_'+field], count)}|")
    lines += ["", f"由错转对 {stats['wins']}，由对转错 {stats['losses']}。"
              "按标注来源计分，负例仍可能有同义答案。", "", "## 变化与剩余错误", "",
              "|问题|目标|原选择|新选择|阅读器判定|", "|---|---|---|---|---|"]
    for r in rows:
        if r["old"] != r["new"] or not r["new_correct"]:
            ids = [r[k] if r[k] is not None else "拒答" for k in ("gold", "old", "new")]
            lines.append("|"+"|".join([r["question"].replace("|","｜"), *ids, r["reason"]])+"|")
    ranking = fingerprint(json.loads(CACHE.read_text(encoding="utf8")))
    lines += ["", f"[逐题记录]({prefix}.json) · [表格]({prefix}.csv)", "",
              f"抽样指纹 {LOCK}", "", f"排序指纹 {ranking}", "", f"代码与参数指纹 {signature}"]
    (root/(prefix+".md")).write_text("\n".join(lines)+"\n", encoding="utf8")
    payload = dict(split=LOCK, ranking=ranking, gate=signature, summary=stats, records=rows)
    (root/(prefix+".json")).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf8")
    with (root/(prefix+".csv")).open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(VERSION, stats, flush=True)


if __name__ == "__main__":
    report(evaluate())

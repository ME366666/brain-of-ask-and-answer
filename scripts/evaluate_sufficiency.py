"""以已启用匹配校准的上一版为对照。两版共用召回与精排序列。"""
import csv
import json
import os
from pathlib import Path

if __name__ == "__main__":
    os.environ.update(GENERATION_MODE="extract", RETRIEVAL_ENGINE="bge", SEARCH_MODE="local",
                      VECTOR_STORE="sqlite", HYDE_MODE="off", ENTITY_REVIEW="neural",
                      EVIDENCE_SUFFICIENCY="on")
    os.environ.setdefault("CMRC_BATCH", "15")

from backend.app.ai import evidence, relevance, semantic_gate, sufficiency, understanding
from scripts.entity_candidates import CACHE, LOCK, VERSION, inputs
from scripts.entity_split import fingerprint
from scripts.evaluate_semantic import compare
from scripts.evaluate_entity import summarize, rate


def evaluate():
    docs, cases = inputs()
    cache = json.loads(CACHE.read_text(encoding="utf8"))
    if cache["split"] != LOCK:
        raise ValueError("Wrong split")
    rows = []
    for case, ranks in zip(cases, cache["rows"], strict=True):
        key, q, gold, group = case
        base = compare(case, ranks, docs)  # 逐题重算并核对 BM25、向量、RRF
        streams = [[(i,i) for i in ranks[s]] for s in ("bm25","vector")]
        ranked = [docs[int(i)] for i in ranks["ranked"]]
        chosen, audit = relevance.decide(q, ranked, 1, *streams)
        if audit.reason == "model_error":
            raise RuntimeError("Model failure")
        selected, reason = sufficiency.refine(q, chosen, audit, ranked, *streams)
        old = chosen[0].chunk_id if chosen else None
        new = selected[0].chunk_id if selected else None
        rows.append(dict(id=key, question=q, group=group, gold=gold, rank=base["rank"],
                         old=old, new=new, old_correct=old==gold, new_correct=new==gold,
                         baseline=audit.reason, reason=reason))
    return rows


def report(rows):
    stats = summarize(rows)
    prefix = f"sufficiency-v{VERSION}"
    root = CACHE.parent
    signature = fingerprint([Path(m.__file__).read_text(encoding="utf8")
                             for m in (evidence, semantic_gate, understanding, relevance, sufficiency)])
    title = {13: "独立测试后复测", 14: "独立测试后复测", 15: "独立自然高重合测试"}.get(VERSION, "开发回归")
    lines = [f"# 第 {VERSION} 批 · {title}", "",
             "关闭 HyDE 和答案生成。两版共用相同的首轮检索结果与精排序列，均启用 NER、NLI 和匹配校准。",
             "", "|指标|上版|增加充分性检查|", "|---|---:|---:|"]
    def add(label, a, b, n):
        if n:
            lines.append(f"|{label}|{rate(a,n)}|{rate(b,n)}|")
    add("融合前五召回", stats["recalled"],stats["recalled"],stats["positive"])
    add("正例首选", stats["old_hits"],stats["new_hits"],stats["positive"])
    for group, title in [("overlap","自然高重合拒答"),("swap","替换实体拒答"),("negative","其他拒答")]:
        sub = summarize([r for r in rows if r["group"] == group])
        add(title, sub["old_reject"],sub["new_reject"],sub["negative"])
    add("正确拒答", stats["old_reject"],stats["new_reject"],stats["negative"])
    add("总体正确", stats["old_total"],stats["new_total"],len(rows))
    lines += ["", f"由错转对 {stats['wins']}，由对转错 {stats['losses']}。",
              "按来源文段计分。高重合负例的原始来源不在库中，标注答案未原样出现，仍可能有同义表述或其他有效答案。",
              "", "## 原错题与新增错误", "", "|问题|目标|上版|新版|复核原因|","|---|---|---|---|---|"]
    for r in rows:
        if not (r["old_correct"] and r["new_correct"]):
            ids = [r[k] if r[k] is not None else "拒答" for k in ("gold","old","new")]
            lines.append("|"+"|".join([r["question"].replace("|","｜"),*ids,r["reason"]])+"|")
    lines += ["",f"[逐题记录]({prefix}.json) · [表格]({prefix}.csv)", "",
              f"抽样指纹 {LOCK}", "", f"代码指纹 {signature}"]
    (root/(prefix+".md")).write_text("\n".join(lines)+"\n", encoding="utf8")
    (root/(prefix+".json")).write_text(json.dumps(dict(split=LOCK, gate=signature, summary=stats,
                  records=rows), ensure_ascii=False, indent=2), encoding="utf8")
    with (root/(prefix+".csv")).open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(VERSION, stats, flush=True)


if __name__ == "__main__":
    report(evaluate())

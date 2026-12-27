"""冻结旧版 NER/NLI 作对照，检索漂移时终止。"""
import os
import json
import csv
from pathlib import Path
from dataclasses import asdict

if __name__ == "__main__":
    os.environ.update(GENERATION_MODE="extract", RETRIEVAL_ENGINE="bge", SEARCH_MODE="local",
                      VECTOR_STORE="sqlite", HYDE_MODE="off", ENTITY_REVIEW="neural")
    os.environ.setdefault("CMRC_BATCH", "11")

from scripts.evaluate_semantic import compare
from scripts.evaluate_entity import summarize, rate
from scripts.entity_candidates import CACHE, LOCK, VERSION, inputs
from scripts.entity_split import fingerprint
from backend.app.ai import relevance, semantic_gate, understanding, evidence


def evaluate():
    docs, cases = inputs()
    cache = json.loads(CACHE.read_text(encoding="utf8"))
    if cache["split"] != LOCK:
        raise ValueError("Wrong split")
    rows = []
    for case, ranks in zip(cases, cache["rows"], strict=True):
        base = compare(case, ranks, docs)
        streams = [[(i,i) for i in ranks[s]] for s in ("bm25", "vector")]
        chosen, audit = relevance.decide(case[1], [docs[int(i)] for i in ranks["ranked"]], 1, *streams)
        if audit.reason == "model_error":
            raise RuntimeError("Model failure")
        old = base["new"]
        new = chosen[0].chunk_id if chosen else None
        rows.append(dict(id=case[0], question=case[1], group=case[3], gold=case[2], rank=base["rank"],
                         old=old, new=new, old_correct=old==case[2], new_correct=new==case[2],
                         baseline=base["audit"]["reason"], audit=asdict(audit)))
    return rows


def report(rows):
    stats = summarize(rows)
    prefix = f"relevance-v{VERSION}"
    root = CACHE.parent
    signature = fingerprint([Path(m.__file__).read_text(encoding="utf8")
                             for m in (evidence, semantic_gate, understanding, relevance)])
    title = "独立实体压力测试" if VERSION == 11 else "开发回归"
    lines = [f"# 第 {VERSION} 批 · {title}", "",
             "同一份 BM25、向量、RRF 与精排序列，关闭 HyDE 和答案生成。仅比较首轮文段。", "",
             "|指标|上版 NER + NLI|加入匹配校准|", "|---|---:|---:|"]
    def add(name, a, b, n):
        if n:
            lines.append(f"|{name}|{rate(a,n)}|{rate(b,n)}|")
    add("融合前五召回", stats["recalled"], stats["recalled"], stats["positive"])
    add("正例首选", stats["old_hits"], stats["new_hits"], stats["positive"])
    for group, name in [("negative","普通拒答" if VERSION>=8 else "缺证据拒答"),("overlap","高重合拒答"),("swap","替换实体拒答")]:
        sub = summarize([r for r in rows if r["group"]==group])
        add(name, sub["old_reject"], sub["new_reject"], sub["negative"])
    add("正确拒答", stats["old_reject"], stats["new_reject"], stats["negative"])
    add("总体正确", stats["old_total"], stats["new_total"], len(rows))
    scored = [r for r in rows if r["audit"]["score"] is not None]
    def brier(fn):
        return sum((fn(r["audit"])-r["old_correct"])**2 for r in scored)/len(scored)
    raw = brier(lambda a:a["signals"]["nli"]["entailment"])
    calibrated = brier(lambda a:a["score"])
    lines += ["", f"由错转对 {stats['wins']}，由对转错 {stats['losses']}。",
              f"在旧版入选的 {len(scored)} 条文段上，以是否命中标注文段为标签，原始蕴含分与融合分的 Brier 分数为 {raw:.4f} 和 {calibrated:.4f}（越低越好）。",
              "自然负例排除标注答案字符串，仍可能存在同义证据。替换题检查替换名称不在库中。", "", "## 原错题与新增错误", "",
              "|题目|目标|旧版|新版|复核|匹配分|","|---|---|---|---|---|---|"]
    for r in rows:
        if r["old_correct"] and r["new_correct"]:
            continue
        a = r["audit"]
        ids = [r[k] if r[k] is not None else "拒答" for k in ("gold","old","new")]
        score = "-" if a["score"] is None else f"{a['score']:.3f}"
        lines.append("|"+"|".join([r["question"].replace("|","｜"),*ids,a["reason"],score])+"|")
    lines += ["", f"[逐题复核]({prefix}.json) · [表格]({prefix}.csv)", "",
              f"抽样指纹 `{LOCK}`", "", f"复核代码指纹 `{signature}`"]
    (root/(prefix+".md")).write_text("\n".join(lines)+"\n", encoding="utf8")
    (root/(prefix+".json")).write_text(json.dumps(dict(split=LOCK, gate=signature, summary=stats,
         brier=[raw,calibrated], records=rows), ensure_ascii=False, indent=2), encoding="utf8")
    with (root/(prefix+".csv")).open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(["编号","问题","类别","目标","融合名次","原首选","新首选","原因","匹配分","缺失实体"])
        for r in rows:
            a = r["audit"]
            writer.writerow([r[k] for k in ("id","question","group","gold","rank","old","new")]+
                            [a["reason"], a["score"], "、".join((a["signals"] or {}).get("missing",()))])
    print(VERSION, stats, raw, calibrated, flush=True)


if __name__ == "__main__":
    report(evaluate())

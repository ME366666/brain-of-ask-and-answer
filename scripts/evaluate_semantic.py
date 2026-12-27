"""只读预先冻结的原始精排顺序，同时检查两路召回、RRF 和最终证据。"""
import csv
from dataclasses import asdict
import json
import os
from pathlib import Path

if __name__ == "__main__":
    os.environ.update(GENERATION_MODE="extract", RETRIEVAL_ENGINE="bge", SEARCH_MODE="local",
                      VECTOR_STORE="sqlite", HYDE_MODE="off", ENTITY_REVIEW="neural")
    os.environ.setdefault("CMRC_BATCH", "5")

from backend.app import retrieval
from backend.app.ai import evidence, local, semantic_gate, understanding
from backend.app.schemas import SearchIn
from scripts.entity_candidates import CACHE, LOCK, VERSION, inputs
from scripts.entity_split import fingerprint
from scripts.evaluate_entity import summarize, rate


def compare(case, row, docs):
    key, q, gold, group = case
    req = SearchIn(request_id=key, tenant_id="holdout", kb_id=f"cmrc{VERSION}", user_id="tester", query=q)
    hits = retrieval.validate_hits(req, local.search(req, docs))
    fused = retrieval.rrf(hits)
    if key != row["id"] or any([c.chunk_id for c in batch] != row[field] for batch, field in
                               [(hits.bm25, "bm25"), (hits.vector, "vector"), (fused, "fused")]):
        raise ValueError(f"Candidate drift: {key}")
    index = {c.chunk_id: c for c in fused}
    ranked = [index[i] for i in row["ranked"]]
    original = evidence.select(q, ranked, 1)
    reviewed, audit = semantic_gate.decide(q, ranked, 1, *[
        [(h.doc_id, h.chunk_id) for h in batch] for batch in (hits.bm25, hits.vector)])
    if audit.reason == "model_error":
        raise RuntimeError("Incomplete neural evaluation")
    old = original[0].chunk_id if original else None
    new = reviewed[0].chunk_id if reviewed else None
    rank = row["fused"].index(gold)+1 if gold in row["fused"] else None
    return dict(id=key, group=group, gold=gold, rank=rank, old=old, new=new,
                old_correct=old == gold, new_correct=new == gold, audit=asdict(audit))


def report(rows, split):
    totals = summarize(rows)
    prefix = f"semantic-v{VERSION}"
    root = CACHE.parent
    kind = {5: "独立验证", 7: "独立边界专项"}.get(VERSION, "开发回归")
    lines = [f"# 第 {VERSION} 批 · NER 与 NLI {kind}", "",
             f"本地 BGE 检索，{64 if VERSION == 5 else 128} 篇候选。两版共用同一精排序列，逐题重跑核对关键词、向量和融合排名。",
             "", "|指标|原实体规则|增加模型复核|", "|---|---:|---:|"]
    def add(label, before, after, count):
        lines.append(f"|{label}|{rate(before, count)}|{rate(after, count)}|")
    add("融合前五召回", totals["recalled"], totals["recalled"], totals["positive"])
    add("正例首选命中", totals["old_hits"], totals["new_hits"], totals["positive"])
    for group, title in [("negative", "普通缺证据拒答"), ("overlap", "高重合缺证据拒答")]:
        sub = summarize([r for r in rows if r["group"] == group])
        if sub["negative"]:
            add("边界缺证据拒答" if VERSION >= 6 else title, sub["old_reject"], sub["new_reject"], sub["negative"])
    add("正确拒答", totals["old_reject"], totals["new_reject"], totals["negative"])
    add("首选或拒答正确", totals["old_total"], totals["new_total"], len(rows))
    ner = sum(r["audit"]["reason"] in ("unresolved", "hard_constraint", "relation_missing",
                                      "accepted", "insufficient_nli") for r in rows)
    nli = sum(r["audit"]["nli"] is not None for r in rows)
    lines += ["", f"NER 复核 {ner} 题，NLI 复核 {nli} 题。由错变对 {totals['wins']} 题，由对变错 {totals['losses']} 题。",
              "", "## 发生改变的题目", ""]
    changed = [r for r in rows if r["old"] != r["new"]]
    if not changed:
        lines.append("本批未发生选择变化。")
    for r in changed:
        lines.append(f"- {r['id']} 由拒答改为文段 {r['new']}，目标编号为 {r['gold']}。")
    lines += ["", "负例取自未收入库的来源，并排除存在标注答案字符串的问题。近义证据仍可能存在。仅统计首轮检索，未运行多轮补查和答案生成。",
              "", f"[判定明细]({prefix}.csv) · [模型复核记录]({prefix}.json) · [原始排名](entity-v{VERSION}-ranks.json)", "",
              f"抽样指纹 `{split}`"]
    (root / (prefix+".md")).write_text("\n".join(lines)+"\n", encoding="utf8")
    with (root / (prefix+".csv")).open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(["问题编号","分组","目标","融合名次","原首选","新首选","复核原因","边界来源","蕴含","中性","矛盾"])
        for r in rows:
            a = r["audit"]
            writer.writerow([r[k] for k in ["id","group","gold","rank","old","new"]] +
                            [a["reason"], a["source"]] + list((a["nli"] or dict.fromkeys(range(3))).values()))
    signature = fingerprint([Path(m.__file__).read_text(encoding="utf8") for m in (evidence, semantic_gate, understanding)])
    (root / (prefix+".json")).write_text(json.dumps(dict(split=split, gate=signature, summary=totals,
                                                   records=rows), ensure_ascii=False, indent=2), encoding="utf8")
    print(VERSION, totals, "NER", ner, "NLI", nli)


if __name__ == "__main__":
    for name in ("ner", "nli"):
        understanding.load(name)
    docs, cases = inputs()
    cache = json.loads(CACHE.read_text(encoding="utf8"))
    if cache["split"] != LOCK:
        raise ValueError("Different split")
    report([compare(c, r, docs) for c, r in zip(cases, cache["rows"], strict=True)], LOCK)

"""新批次 CMRC 配对验证，原始召回、旧精排及新证据核对各自单独计数。"""
import csv
import json
import os
from pathlib import Path

if __name__ == "__main__":
    os.environ.update(GENERATION_MODE="extract", RETRIEVAL_ENGINE="bge", SEARCH_MODE="local",
                      VECTOR_STORE="sqlite", HYDE_MODE="off")

from backend.app import retrieval
from backend.app.ai import evidence, local
from backend.app.schemas import SearchIn
from scripts.entity_candidates import CACHE, LOCK, VERSION, inputs
from scripts.entity_split import fingerprint


def compare(case, record, docs):
    key, q, gold, group = case
    req = SearchIn(request_id=key, tenant_id="holdout", kb_id=f"cmrc{VERSION}", user_id="tester", query=q)
    hits = retrieval.validate_hits(req, local.search(req, docs))
    fused = retrieval.rrf(hits)
    if (record["id"] != key or record["bm25"] != [c.chunk_id for c in hits.bm25]
            or record["vector"] != [c.chunk_id for c in hits.vector]
            or record["fused"] != [c.chunk_id for c in fused]):
        raise ValueError(f"Candidate drift: {key}")
    index = {c.chunk_id: c for c in fused}
    ranked = [index[i] for i in record["ranked"]]
    old = ranked[0].chunk_id if ranked else None
    accepted = evidence.select(q, ranked, 1)
    new = accepted[0].chunk_id if accepted else None
    rank = record["fused"].index(gold)+1 if gold in record["fused"] else None
    reason = evidence.rejection(q, ranked[0]) if ranked else ""
    return dict(id=key, group=group, gold=gold, rank=rank, old=old, new=new, reason=reason,
                old_correct=old == gold, new_correct=new == gold)


def summarize(rows):
    positives = [r for r in rows if r["gold"] is not None]
    negatives = [r for r in rows if r["gold"] is None]
    return {
        "count": len(rows), "positive": len(positives), "negative": len(negatives),
        "recalled": sum(0 < (r["rank"] or 0) <= 5 for r in positives),
        "old_hits": sum(r["old_correct"] for r in positives),
        "new_hits": sum(r["new_correct"] for r in positives),
        "old_reject": sum(r["old_correct"] for r in negatives),
        "new_reject": sum(r["new_correct"] for r in negatives),
        "new_false_reject": sum(r["old_correct"] and r["new"] is None for r in positives),
        "old_total": sum(r["old_correct"] for r in rows),
        "new_total": sum(r["new_correct"] for r in rows),
        "wins": sum(r["new_correct"] and not r["old_correct"] for r in rows),
        "losses": sum(not r["new_correct"] and r["old_correct"] for r in rows),
    }


def rate(n, count):
    return f"{n}/{count}（{n/count:.2%}）"


def write_report(rows):
    out = CACHE.parent
    total = summarize(rows)
    purpose = "开发回归，已用于规则修订" if VERSION < 4 else "独立验证，未参与规则修订"
    lines = [f"# 第 {VERSION} 批检索评测 · {purpose}", "",
             "评测采用 CMRC 2018 验证集的独立抽样。排除此前各批候选库、缺证据问题来源和重复问句。"
             "使用本地 BGE、SQLite、原文摘录，关闭 HyDE。两版共用同一精排顺序，仅比较证据核对前后的首轮选择。",
             "", f"逐题重跑并核对 {len(rows)} 条记录。BM25、向量与 RRF 文段编号和顺序均一致。",
             "", "|指标|原版|加入证据核对|", "|---|---:|---:|"]
    def add(label, old, new, count):
        lines.append(f"|{label}|{rate(old, count)}|{rate(new, count)}|")
    add("融合召回 Recall@5", total["recalled"], total["recalled"], total["positive"])
    add("正例首选命中", total["old_hits"], total["new_hits"], total["positive"])
    for group, label in [("negative", "普通缺证据题拒答"), ("overlap", "高重合缺证据题拒答")]:
        sub = summarize([r for r in rows if r["group"] == group])
        add(label, sub["old_reject"], sub["new_reject"], sub["negative"])
    add("整体正确拒答", total["old_reject"], total["new_reject"], total["negative"])
    add("首选或拒答正确", total["old_total"], total["new_total"], len(rows))
    lines += ["", f'由错变对 {total["wins"]} 题，由对变错 {total["losses"]} 题。原本首选正确、本轮误拒 {total["new_false_reject"]} 题。',
              "", "## 变更记录", "", "|题号|分组|原首选|新首选|原首选未通过的原因|", "|---|---|---|---|---|"]
    for r in rows:
        if r["old"] != r["new"]:
            lines.append(f'|{r["id"]}|{r["group"]}|{r["old"] or "拒答"}|{r["new"] or "拒答"}|{r["reason"]}|')
    lines += ["", "## 解释与复核", "",
              "每题一个目标文段，前五召回按目标是否进入 RRF 前五计算。拒答按首轮无可选证据计数，未覆盖完整多轮补查。"
              "负例的来源和所有标注答案字符串都已从候选库中排除，仍可能有近义证据。高重合组通过问题双字覆盖率选取，不能直接代表线上问题分布。",
              "", "仍然错误的题号为 " + "、".join(r["id"] for r in rows if not r["new_correct"]) + "。",
              "", f"[逐题对照](entity-v{VERSION}.csv) · [逐题召回与精排名次](entity-v{VERSION}-ranks.json)",
              "", f"抽样指纹 `{LOCK}`"]
    (out / f"entity-v{VERSION}.md").write_text("\n".join(lines)+"\n", encoding="utf8")
    with (out / f"entity-v{VERSION}.csv").open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(["题号", "样本组", "目标编号", "融合名次", "旧首选", "新首选", "核对原因", "旧判定正确", "新判定正确"])
        writer.writerows(r.values() for r in rows)
    info = dict(split=LOCK, gate=fingerprint(Path(evidence.__file__).read_text(encoding="utf8")),
                summary=total, records=rows)
    (out / f"entity-v{VERSION}.json").write_text(json.dumps(info, indent=2, ensure_ascii=False), encoding="utf8")
    print(total)


if __name__ == "__main__":
    docs, cases = inputs()
    cache = json.loads(CACHE.read_text(encoding="utf8"))
    if cache["split"] != LOCK:
        raise ValueError("Different split")
    write_report([compare(case, row, docs) for case, row in zip(cases, cache["rows"], strict=True)])

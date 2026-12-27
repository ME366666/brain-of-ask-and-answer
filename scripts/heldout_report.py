"""将逐题结果转换为小组可以复核的 Markdown 和 Excel 兼容 CSV。"""
import csv
import json
import math
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parents[1] / "data"
ARMS = {"old": "原 BGE", "fixed": "修复精排", "hyde": "修复精排 + HyDE"}


def outcome(row, arm):
    selected = row[arm]["selected"]
    if row["gold"] is None:
        return "正确拒答" if selected is None else "无依据选段"
    if selected == row["gold"]:
        return "正确"
    if row["gold"] not in row[arm]["rrf"]:
        return "未召回"
    return "精排后留空" if selected is None else "错选文段"


def render(report, folder=ROOT):
    rows = report["records"]
    pos, neg = report["positives"], report["negatives"]
    assert len(rows) == pos + neg == len({r["id"] for r in rows})
    durations = sorted(r["generation_ms"] for r in rows)
    lines = ["# CMRC 2018 独立检索评测", "",
             f"从验证集抽取 128 篇候选文段。{pos} 道正例按首选文段编号评分，{neg} 道缺证据问题按是否留空评分。评测只走首轮检索和精排，不调用答案生成器。",
             "", "|版本|融合前五命中|首选正确|召回后留空|错选文段|正确拒答|合计正确|",
             "|---|---:|---:|---:|---:|---:|---:|"]
    for arm, label in ARMS.items():
        m = report["summary"][arm]
        assert m["total_correct"] == sum(r[arm]["selected"] == r["gold"] for r in rows)
        lines.append(f'|{label}|{m["hit_at_5"]}/{pos}|{m["top1"]}/{pos}|{m["false_filter"]}|'
                     f'{m["wrong_source"]}|{m["correct_rejections"]}/{neg}|'
                     f'{m["total_correct"]}/{len(rows)} ({m["total_correct"]/len(rows):.2%})|')
    lines += ["", "## 逐题变化", ""]
    for left, right in [("old", "fixed"), ("fixed", "hyde")]:
        changed = [r for r in rows if r[left]["selected"] != r[right]["selected"]]
        wins = sum(r[right]["selected"] == r["gold"] for r in changed)
        losses = sum(r[left]["selected"] == r["gold"] for r in changed)
        rankings = sum(r[left]["rrf"] != r[right]["rrf"] for r in rows)
        shared = sum(r[left]["selected"] == r[right]["selected"] != r["gold"] for r in rows)
        lines.append(f"- 从 {ARMS[left]} 到 {ARMS[right]}，{rankings} 题的融合候选或顺序改变，"
                     f"{len(changed)} 题改变最终选择。{wins} 题由错变对，{losses} 题由对变错，"
                     f"{shared} 题维持相同的错误选择。")
    failed = [r["id"] for r in rows if r["hyde"]["selected"] != r["gold"]]
    lines += ["", "HyDE 组错误题号为 " + "、".join(f"`{key}`" for key in failed) + "。"] if failed else []
    lines += ["", "## 生成成本", "",
              f'本地 Qwen 产生可用假设段落 {report["generated"]}/{len(rows)} 次。其余回退到原查询。'
              f'生成耗时中位数 {median(durations)/1000:.2f} 秒，P95 为 {durations[math.ceil(.95*len(rows))-1]/1000:.2f} 秒。'
              "包含首次加载及本机其他任务的影响。",
              "", "## 解释与复核", "",
              "召回后留空指目标位于两路候选并集中，但没有任何片段通过精排。错选文段包含召回遗漏后选错的情况。"
              "负例由排除原文段及标注答案字符串构造，可能仍有近义证据。命中率衡量检索结果，不代表最终答案准确率。",
              "", "逐题结果见 [CSV](cmrc-details.csv) 和 [JSON](cmrc-report.json)。"
              "CSV 的空编号表示没有结果。按题号可以在固定版本验证集中复查。", "",
              f'抽样指纹 `{report["split"]}`']
    (folder / "cmrc-summary.md").write_text("\n".join(lines)+"\n", encoding="utf8")
    with (folder / "cmrc-details.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["题号", "目标", "生成成功", "生成毫秒"] +
                        [label + field for label in ARMS.values() for field in ["首选", "判定", "融合名次"]])
        for row in rows:
            items = [row["id"], row["gold"], row["generated"], row["generation_ms"]]
            for arm in ARMS:
                ranks = row[arm]["rrf"]
                items.extend([row[arm]["selected"], outcome(row, arm),
                              ranks.index(row["gold"])+1 if row["gold"] in ranks else None])
            writer.writerow(items)


if __name__ == "__main__":
    render(json.loads((ROOT / "cmrc-report.json").read_text(encoding="utf8")))

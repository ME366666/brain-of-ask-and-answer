# 第三轮问答回归

在 5f24485 上运行内置脱敏题集，固定每路 K=5、baseline、原文摘录。通过条件为命中金标证据文字且文档和分块编号匹配，或按预期拒答且无引用。

|检索方式|通过|正确拒答 / 应拒答|返回答案|
|---|---|---|---|
|mock|37/50|11/12|27|
|local|47/50|12/12|35|

本地误拒 E17（婚假时长）、E20（育儿假时长）、E49（试用期工资下限）。可用题号在 tests/qa50.csv 和生成的 JSONL 中复查各轮检索及证据。保留原始测试集，不按题号修改检索逻辑。

## 复现

在仓库根目录使用新文件名，已有文件不会被覆盖。

```powershell
python -m scripts.qa50 data/r12.jsonl
python -m scripts.release_report data/r12.jsonl
```

## 语义评测

本次没有运行外部裁判。取得同一次运行的 scripts.judge_qa50 输出后，使用以下命令。两个文件必须来自同一批次，脚本可验证题号、模式和作答状态，不能识别同状态下的答案更换。

```powershell
python -m scripts.release_report data/r12.jsonl --scores data/r12-judge.jsonl
```

忠实度和答案相关性各自仅比较两组均回答且都有有效分数的题，paired 为有效配对数。缺失值不计零分。拒答正确率单独统计。规则通过率不能代替语义评测。

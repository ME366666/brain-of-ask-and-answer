# B · 肖永乐的检索开发与评测

## 本机演示

先安装 Python 3.11 和 BGE 双模型。Qwen2.5 仅用于可选的生成式检索。新增的生成式检索和评测见 [HyDE 与独立验证](B-HyDE与独立验证.md)。双击根目录的 tools/models/start-bge.cmd，看到 Uvicorn 启动提示后打开 [问答页](http://127.0.0.1:8000/)。该入口强制本地 BGE、SQLite 和原文摘录，按 Ctrl+C 停止。[健康检查](http://127.0.0.1:8000/api/health) 的 retrieval_engine 应为 bge，vector_store 应为 sqlite。普通 start.cmd 保持团队默认配置。

1. 选择人事制度，问“结婚能休息多少日”，核对婚假条款。
2. 再问“结婚能带薪休息多少日”。该样本没有说明带薪政策，预期拒答。
3. 新建会话，问“试用期员工如何申请年假？”，再问“他们要提前几天申请？”，核对第十九条。
4. 切到流程样本重复上一步。只有申请步骤，追问应拒答，无引用。

## 在另一台电脑复现

从项目根目录执行。首次安装和下载需要联网。公开模型存放在忽略目录 data/models，合计约 321 MB。模型采用 Xenova 转换的 bge-small-zh-v1.5 和 bge-reranker-base，固定版本见 backend/app/ai/neural.py。下载脚本核对文件长度和仓库摘要。问答阶段没有自动下载操作。

```powershell
python start.py --setup
.\.venv\Scripts\python.exe -m pip install -r requirements-bge.txt
.\.venv\Scripts\python.exe -m scripts.download_bge
.\tools/models/start-bge.cmd
```

## 算法与边界

- US10、12、13 读取同一授权会话最近四轮。继承人群、话题，遇到失败清空，识别到明确的新话题则重新开始。按原问、简写、扩展分轮检索，命中即停。原有模板用于常见流程问法，启用 HYDE_MODE=qwen 可额外在本机生成假设段落并编码。planned_queries 是备选问法，实际轮次见评测接口 attempts。
- US14、15 基础版用中文双字 BM25 与 TF-IDF。增强版加入 jieba 搜索分词和 512 维 BGE。正文按 340 字窗口、280 字步长拆分，取各窗口 CLS 归一化后均值，再归一化。查询余弦低于 0.36 的结果不进入融合。进程内最多复用八个词法索引。
- US16、17 两路各取前五，按文档和片段联合去重，RRF 累加 1/(60+rank)。重排先检查假种、期限等条件，再用 BGE 交叉编码器打分，取各窗口最大 logit。字面重合弱时默认要求 logit 至少为 1，仅对有明确领先信号的本地向量首位放宽，详见独立验证说明。其余至少为 -3.5。按适用人群优先，再结合词项覆盖、标题和有界模型加分。阈值为小样本经验参数，模型分数不是正确率。
- SQLite 在 data/bge-vectors.sqlite3 保存按租户、库和模型版本隔离的向量矩阵。快照包括有序文档与片段编号、标题和正文。变更后整库重算，片段位置和原文始终取当前授权快照。空库不检索，旧缓存可能保留在磁盘，正式删除流程需另做清理。适合小规模脱敏语料。
- 任务一 HTTP 仍须核对真实服务的名次约定、授权和字段。已验证本机模拟服务，尚未与真实服务对接。启用 BGE 后，HTTP 模式使用上游两路排名和本地重排。BGE 模型或存储故障返回 unavailable，避免静默切换到样本库。

## 对照结果

双击 tools/tests/compare-retrieval.cmd 重新生成六份 JSON。脚本使用内置脱敏材料和独立 benchmark 租户，不读取用户导入的知识库。每题以首轮选中目标条款或正确拒答计一分。以下样本参与过调试，不能作为独立测试集的准确率承诺。

|样本|基础版|BGE 版|
|---|---:|---:|
|原有 12 条正例和 3 条流程问法|15/15|15/15|
|扩展人事正例|14/16|16/16|
|扩展人事无依据问题|9/9|9/9|
|校园服务，9 条正例和 3 条无依据问题|5/12|12/12|

原 15 题上，单路向量 MRR@5 从 0.9500 降到 0.8722，融合 MRR@5 从 0.8667 升到 0.8722。扩展正例上，向量 MRR@5 从 0.9375 升到 0.9688。MRR 为目标排名倒数的平均值，前五未命中计零。校园初测 BGE 为 9/12，补充开放时间依据检查后为 10/12。续借图书和实验设备使用前提两题均曾被精排误过滤。本轮加入分差和双路首位一致性检查后，在 BGE 和 BGE + HyDE 两种配置下均为 12/12。

- 人事材料见 data/retrieval-report.json、retrieval-report-extra.json 以及带 -bge 后缀的对应文件。包含两路原文、分数、名次、融合顺序和最终证据。
- 校园结果见 data/campus-baseline.json 和 data/campus-bge.json。包含期望编号、首选编号、融合前五和逐题结果。

## 回归与向量数据库

```powershell
$env:RETRIEVAL_ENGINE='baseline'
.\.venv\Scripts\python.exe -m pytest -q
$env:RETRIEVAL_ENGINE='bge'
.\.venv\Scripts\python.exe -m pytest -q
```

普通回归跳过独立数据库测试。完整验证使用 Node.js 和临时 PGlite 数据库，仅监听 127.0.0.1 的 25439 端口，结束后关闭。已安装测试组件的本机只需第二行。测试覆盖向量写入、复用、替换和 SQLite 排序对照。

```powershell
npm.cmd install --prefix data/pgtest --ignore-scripts --no-audit --no-fund @electric-sql/pglite@0.6.4 @electric-sql/pglite-pgvector@0.2.0 @electric-sql/pglite-socket@0.3.5
node scripts/test_pgvector.mjs
```

正式开发库按[数据库说明](数据库.md)配置 VECTOR_DSN。新建 Compose 数据卷自动执行 infra/02_bge.sql，已有开发库需要先单独执行该文件。独立表 qa_bge_chunks 保留 512 维向量，按租户、库、模型版本和快照精确余弦排序，未使用近似索引。下列命令在配置好数据库后运行。当前机器验证的是嵌入式 pgvector，尚未验收 Docker PostgreSQL 16 的并发和性能。

```powershell
$env:GENERATION_MODE='extract'
$env:SEARCH_MODE='local'
$env:RETRIEVAL_ENGINE='bge'
$env:VECTOR_STORE='pgvector'
.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

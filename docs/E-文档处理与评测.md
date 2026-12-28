# E · 从资料解析到问答复测

## 一、离线解析

以下命令在项目根目录的 PowerShell 中运行，Python 版本为 3.11。首次安装需要下载依赖。命令只生成预览文件。

```powershell
python start.py --setup
$py = '.\.venv\Scripts\python.exe'
$env:GENERATION_MODE='extract'
& $py -m scripts.parse_documents tests/fixtures/training.md --kb hr --output data/training-preview.json
Get-Content -Encoding UTF8 data/training-preview.json | ConvertFrom-Json
```

允许一次列出多个文件。默认租户 demo，`--limit` 指定每个片段的最大字符数，范围 64–5000，默认 420。重复输入同一文档、导出到已存在的路径或指定 chunks.json 均会报错。批次中任一文档失败时不发布整批结果。每个文件在终端输出 job_id、解析状态、成功片段数或失败码。

|格式|读取内容和定位|边界|
|---|---|---|
|PDF|按页提取文本，保留页码、提取后的行号和条款|加密文件拒收。纯扫描件返回 ocr_required，混合文件标记无文本页，需人工核查|
|Word .docx|正文、标题样式、表格行，记录段落或表格位置|不臆测 Word 页码，不读取页眉、图片或文本框。旧 .doc 需先另存为 .docx|
|Markdown .md / .markdown|按井号标题、段落和条款划分，记录原始行号|按纯文本读取，不执行 HTML、外部链接或嵌入内容|
|TXT|中文条款、段落、行号|与 Markdown 均先尝试 UTF-8，失败时尝试 GB18030|

文件上限 20 MiB，PDF 500 页，DOCX 解压目录合计 80 MiB、最多 2000 个成员，清洗后每文档最多 200 万字符、1 万个片段。合并重复空格并移除不可见字符，优先在段落、句末切分。型号不超过片段上限时尽量保持完整。片段引用保留清洗后的原文，不注入假设文本。

**导入前务必确认数据范围。** 现有 `scripts.import_chunks` 会把整批语料设为本地完整快照，未包含的库将无可检索的资料。只在空白测试副本验证以下流程。已有自定义语料时先保留备份，工具默认拒绝覆盖。

```powershell
& $py -m scripts.import_chunks data/training-preview.json
$env:SEARCH_MODE='local'
python start.py
```

在人事库问“安全培训每年安排几次？”，预期包含“两次”。展开引用应看到 training.md 和“安全培训”。将临时副本的 `data/chunks.json` 另存移出原路径即可恢复内置样例。无需导入也可以运行 `python -m pytest tests/test_documents.py -q` 完成临时目录端到端验证。

## 二、本地上传与处理状态

在 local 模式登录管理员或持有该库 manage 权限的账号。在“账号与授权”选择库编号，进入“文档管理”。上传 tests/fixtures/training.md，先核对处理编号，再问“安全培训每年安排几次？”。引用应来自该文件，答案为两次。演示身份没有管理权限。HTTP 路径只增加一份资料，不会覆盖本地导入快照。

|操作|约定|
|---|---|
|POST /api/knowledge-bases/{kb_id}/documents?background=true|multipart 的 file 字段，202 返回 id 和 parsing。空文件 422，超限 413，格式不支持 415。省略查询参数保留同步兼容行为|
|GET 同一路径或追加 /{id}|列表按 page、size 分页。页面对处理中条目每秒刷新一次，切库取消旧结果。小文件可能直接显示 ready|
|DELETE 同一路径追加 /{id}|失败记录可移除，修复文件后重新上传。删除可用文档后，原引用不可访问|

上传进入 parsing。生成完整片段后进入 indexing，使用当前库与新增片段预热本地检索，写入前再次检查库、账号及管理权限。在同一事务内移除任务、发布文档，页面显示 ready。失败记录显示 failed 和稳定的 error_code，失败资料不参加检索。处理表 DocumentJob 与原文档表分开，启动时自动建表。默认单进程运行，原始文件只在内存中，重启后未完成的任务标为 interrupted，需重新上传。多进程部署前需改用共享队列及任务租约。

### 解析服务调用



[服务](../backend/app/services/documents.py) 只解析，不接管 C 的权限、数据库和上传路由。由上传接口在完成管理员或管理权限校验后，从受信任的用户、库和文档记录取标识。示例中的变量均来自后端。

```python
from backend.app.services.documents import parse_document, DocumentError

try:
    chunks, warnings = parse_document(
        filename, content, tenant_id=actor.tenant_id, kb_id=kb.id, doc_id=document.id
    )
except DocumentError as exc:
    error_code = str(exc)
    raise
```

- 同步函数返回 `(list[Chunk], list[str])`，片段可直接交给 B。可选 `on_status` 回调依次收到 parsing、parsed 或 failed。CLI 独立分配任务号，HTTP 场景由服务端统一分配。
- 当前本机后台任务使用工作线程。生产环境还需隔离进程、网关限流、超时、内存限制及文件检查。解析完成事件 parsed 仅表示片段已生成。
- 建议 unsupported_type 返回 415，file_too_large 返回 413，其余错误按 422 或后台 failed 处理。失败时保留原索引，不用错误文本或半批内容构建新索引。
- 片段标题只取文件名，location 保存条款和位置。同一文档、位置和正文生成稳定的 chunk_id。CLI 未指定文档编号时按文件名与原始字节计算，正式上传由 C 传持久化 doc_id。

## 三、复现 50 题双模式结果

[标准集](../tests/qa50.csv) 按库号和问题联合去重。E01–E14 取自基础集，剔除了模拟超时。E15–E39 将 B 的 25 条检索样例扩充为带参考答案和证据的问答。E40–E50 补充边界及跨库反例。E04 与 E50 刻意使用相同问题，库权限和答案预期不同。

```powershell
python start.py --setup
.\.venv\Scripts\python.exe -m scripts.qa50 data/qa50-run1.jsonl
python -m venv .venv-ragas
$r = '.\.venv-ragas\Scripts\python.exe'
& $r -m pip install -r requirements-ragas.txt
& $r -m scripts.score_qa50 data/qa50-run1.jsonl --csv data/qa50-run1.csv
```

独立环境避免与应用的 LangChain 版本冲突。重新跑时换输出名。生成脚本强制内存库、固定仓库样本和离线摘录，不打开本地导入语料。每题独立调用 `POST /api/evaluation/query`，只发送库号、问题和 K。逐题记录各轮问法、候选排名、上下文、实答和最终引用。评测输出放在被忽略的 data 目录，禁止把个人资料、凭据或真实聊天日志提交到仓库。

### 逐题与跨版本复核

scripts.qa50 与 scripts.export_partner 均在写入前核对固定样本库、问题、片段原文、名次、查询参数和回答引文。前者导出 mock 和 local 各 50 行。后者导出 50 条标准问答、6 条参数对照、一次追问及一次超时。文件只留在 data 下。使用 CLI 便于批量复测，不在普通用户页面开放评测数据。

用同一题集生成不同批次的 JSONL 后，使用独立评测环境比较各批次的 local 结果。每份输入都需要完整的双模式数据，标签只能含字母、数字、点、下划线和短横线。

~~~powershell
& $r -m scripts.compare_qa50 --run first data/qa50-run1.jsonl --run latest data/qa50-run2.jsonl --csv data/comparison.csv
~~~

## 四、可选的语义裁判

需要单独授权才能把样题、回答和片段发送到 DeepSeek，可能产生费用。该步骤默认关闭。使用上节的独立环境、[本地 BGE 编码器权重](B-检索与评测.md)以及在本机安全配置的模型凭据。

```powershell
& $r -m pip install -r requirements-judge.txt
& $r -m scripts.judge_qa50 data/qa50-run1.jsonl data/qa50-judge1.jsonl --allow-deepseek
```

对已回答样本运行 RAGAS Faithfulness 与 AnswerRelevancy。前者基于最后一次生成上下文核对结论，后者使用一次反向生成问题和本地 BGE 向量相似度。strictness 为 1，以控制费用。两组均用同一裁判。拒答另计，异常分数保留为空并返回失败状态。比较时同时报告有分数的题数，建议另按两组都回答的相同题号比较。实际离线结果和限制见[测试报告](E-测试报告.md)。

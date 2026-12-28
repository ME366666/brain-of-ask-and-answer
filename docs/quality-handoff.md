# 问答大脑 → 质量卫士 · 评测契约 v0.3

先读 gold.jsonl 的 50 题标准答案，再按 id 关联 runs.jsonl 前 50 行的 response。后 8 行是 E01 的 K=1/3/5 × 重排开关、一次指代追问和一次超时，单独统计。样本来自教学语料 mock/chunks.json、local 基线和 extract 离线摘录。它们用于开发验证，不代表线上模型得分。仅限组内联调。

## 离线启动

解压后运行 python replay.py，在另一终端执行以下 PowerShell。只需 Python 3，回放仅监听本机，不校验身份，不支持任意新题。无匹配返回 404。也可以直接读 JSONL。

~~~powershell
$item = Get-Content -Encoding utf8 runs.jsonl -TotalCount 1 | ConvertFrom-Json
$body = [Text.Encoding]::UTF8.GetBytes(($item.request | ConvertTo-Json))
Invoke-RestMethod http://127.0.0.1:8765/api/evaluation/query -Method Post -ContentType application/json -Body $body
~~~

## 实际服务

POST /api/evaluation/query，JSON，Authorization: Bearer <独立评测令牌>。地址、授权库和临时凭证由双方联调时单独约定。默认关闭 404，令牌错误 401，越库 403，参数错误 422。只发送 kb_id、question 和可选 top_k（1–20，默认5）、rerank_enabled（默认 true）、previous_question（前一问，默认空）。不要提交标准答案、参考片段或模型密钥。真实接口按 openapi.json 对接。新增两项参数需本分支合入后使用。

## 统计约定

- 首轮 attempts[0].retrieved 按 rank 排序，与 references 的 (doc_id, chunk_id) 去重匹配。Recall@K = 命中数 / 金标数，Precision@K = 命中数 / K。无金标拒答题单列。补查效果另报，不能合并多轮冒充首轮。
- Faithfulness 使用 answer 和最后一轮 contexts[].text。Relevancy 使用 question、必要时的 previous_question 和 answer。citations 只代表最终引用。status 为 refused 单列拒答正确率，timeout、budget、unavailable 记录故障，不当作正常回答。latency_ms 不含前端打字时间。
- 同一语料、问题、模型和 K 下比较 rerank_enabled。关闭时使用 RRF 顺序并保留证据筛选。chunk 大小需知识中枢提供不同切分版本及对应金标映射，不能在问答时修改。50 题不保证覆盖多跳和指代，质量卫士需补充独立金标与裁判规则。记录语料版本、接口版本、裁判模型和参数。

## 第一组 0.2.0 联调边界

第一组负责语料、分块和索引。正式金标以其实际 knowledge_base_id、document_id、chunk_id 为准。本组对外用 kb_id 指代本组授权库别名，doc_id 对应上游 document_id，chunk_id 原样保留子块 UUID。调用前双方先确认别名到 UUID 的对应关系。原文只取 content，生成背景不计为原文。切分或重建索引后重新对齐金标。本包 hr 和 fixture 是本地教学库，其片段编号不能与第一组 UUID 混算。质量卫士只需要问答大脑的评测令牌，无需第一组密钥或数据库权限。

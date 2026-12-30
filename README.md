# 问答大脑 V1.2 · 双库正式入口

本项目使用老师提供的 MySQL 和 PostgreSQL 两个数据库。仓库包含已脱敏的课程初始化脚本。可选原始文件校验见[课程双库说明](docs/课程双库.md)。

本机已部署第一组服务时，按[三库联调步骤](docs/任务一对接.md)初始化。之后三个课程库的检索和溯源全部由第一组提供，第二组负责问答。未配置第一组的独立环境仍能使用老师双库。

双击根目录 **start.cmd**，首次运行按提示设置管理员。服务就绪后会自动打开默认浏览器，登录地址为 http://127.0.0.1:8000/ 。如需仅启动服务，可执行 start.cmd --no-browser。

登录后直接提问，系统自动检索本租户所有在用知识库。管理员可在右上角「设置」中浏览全文或新建本地库。联调库通过第一组管理文档。资料入库后自动对全员开放，包括之后注册的账号。会话、引用记录和反馈只对本人可见。

使用老师提供的课程资料时，可以试问“年假提前几天申请？ERR-3011 如何处理？”，点击引用查看原文和位置。也可以先问“ERR-3011 如何处理？”，再问“那它影响采集吗？”。旧版单库会话仍可查看，在其中发送新问题会自动新建会话。添加知识库后可以在原跨库会话中继续提问。

[员工问答界面](docs/images/employee-chat.png) · [管理员知识库设置](docs/images/admin-libraries.png)

- Windows x64 交付包请完整解压到可写短路径。需要 Docker Desktop 使用 Linux 容器。包中包含 Python 运行时、BGE 和 Qwen 权重。首次使用 Docker 可能需联网获取镜像。
- GitHub 源码版另需 Python 3.11 x64。首次启动会安装依赖并获取固定版本的本地模型。前端已经构建。
- 只初始化并检查双库可运行 `start.cmd --check`。该命令会初始化课程数据和检索索引，保留已有账号与聊天。不会创建默认密码。新账号注册登录后即可提问。
- 首次启动直接导入老师提供的 3 个知识库、11 篇文档、121 个片段和 110 条原始向量。MySQL 的 ai_rag 保存业务与正文。PostgreSQL 的 ai_rag_vector 保存 1024 维课程向量和独立的 512 维本地 BGE 索引。正常启动不会使用 SQLite。输入框下方可切换 DeepSeek Flash 和离线模式。已配置密钥时首次默认使用 DeepSeek，适用于全部现有和新增的知识库。选择按浏览器账号保存，从下一次提问生效。没有密钥时使用离线模式。
- 使用 DeepSeek 会向 api.deepseek.com 发送问题和相关资料片段，可能产生费用。仅上传获准共享及相应处理的资料。需要整套服务离线摘录时，在本机 .env.course 设置 QA_COURSE_GENERATION=extract 并重启。默认值 auto 根据本机密钥启用模型。
- 本机数据库卷与 .env.course 必须配套保存。请不要向团队转交本机配置和密码。切换不同目录前先停止上一个应用。同一电脑上已有 qa-course 数据卷时应使用原项目目录，避免其他副本重新初始化。

[双库部署、模型开关及验收记录](docs/V1.2双库验收.md) · [课程数据来源与旧环境切换](docs/课程双库.md) · [任务一接口](docs/任务一对接.md)

### 其他工具

原有脚本移入 tools。offline 用于 SQLite 离线对照，admin 用于凭据与管理员初始化，tests 用于回归，models 用于算法实验。部分历史实验额外需要开发虚拟环境、独立数据集或权重。下列开发说明中的旧命令应按所在目录运行。

在 PyCharm 中直接运行根目录 start.py 与双击 start.cmd 使用同一套老师双库。只需验证时运行 python start.py --check。不要同时启动两个问答服务。

## 开发及历史对照环境

在共享知识库中提问，查看回答及出处，按请求编号复查结果。本仓库可以独立运行。任务一提供检索、任务三调用评测都属于可选对接，双方协议还需确认。

### 开发环境启动

Windows x64 安装 Python 3.11。已有仓库的同学请先保存手头改动，在干净的 main 上执行 `git pull --ff-only origin main`。首次下载可执行以下命令。

```powershell
git clone https://github.com/ME366666/brain-of-ask-and-answer.git
cd brain-of-ask-and-answer
$env:GENERATION_MODE = 'extract'
$env:SEARCH_MODE = 'local'
python start.py --test
python start.py --offline
```

以上命令要求 `python --version` 显示 3.11。首次安装从 PyPI 获取锁定依赖，仓库已附 Vue 构建结果。有完整 wheelhouse 的 Windows 分发包可离线安装。日常也可双击 `tools/offline/start.cmd`，默认 auto 会读取本机模型凭据，有凭据时可能联网计费。上面的 extract 命令可保证该终端启动的服务只摘录原文。仅监听本机，关闭服务按 Ctrl+C。

打开 [问答页](http://127.0.0.1:8000/) 或 [接口调试页](http://127.0.0.1:8000/docs)。[健康检查](http://127.0.0.1:8000/api/health) 可查看检索、数据库和生成模式。以下步骤使用默认样本。登录页可选“用演示身份浏览”（需启用 QA_ALLOW_DEMO）。注册普通账号后即可直接提问。

|操作|预期|
|---|---|
|问“年假提前几天申请？”|回答包含提前 5 个工作日，引用可定位到第十九条|
|问“ERR-3011 如何处理？”|可查看引用中的故障代码和处理步骤|
|管理员上传新资料后，用原员工账号提问|文档就绪后可直接检索，无需分配或重新登录|

## 现在可以并行开发

|负责人|先做什么|入口|
|---|---|---|
|A 栗紫蕾 · 架构|维护公共类型、状态图、生成、追踪、跨组协议，复核合并|[架构与分工](docs/架构与分工.md) · [模型配置](docs/A-生成与联调.md)|
|B 肖永乐 · 算法|维护多轮改写、双路召回、BGE 重排与向量索引，对照扩展题集复测|[本地检索](backend/app/ai/local.py) · [检索适配](backend/app/retrieval.py)|
|C 侯佳欣 · 后端|维护 JWT 登录、共享目录和会话隔离，继续实现管理接口|[接口](docs/接口约定.md) · [数据设计](docs/数据库.md)|
|D 孟垂娟 · 前端|维护登录、注册、问答及管理员设置|[前端](frontend/src) · [待实现接口](docs/管理接口草案.md)|
|E 谢雪婷 · 测试与数据|[解析文档与复测](docs/E-文档处理与评测.md)，维护 50 题金标、指标和缺陷记录|[验收记录](docs/验收记录.md) · [评测和导出](docs/任务三对接.md)|

团队共用 `main`。各自建立本地工作分支，准备合入时再推送自己的分支并提 PR，A 统一评审。详细步骤见 [协作说明](CONTRIBUTING.md)。查看 [三轮安排](docs/首轮看板.md)、[故事清单](docs/backlog.csv) 和 [验证范围](docs/验证范围.md)。

## 选择运行方式

- `local` 默认使用随仓库提供的样本。支持导入自有片段，使用 BM25、TF-IDF 余弦和规则重排。`mock` 固定使用演示编号和主题向量。`http` 按[任务一协议](docs/任务一对接.md)请求独立服务，出错直接返回失败状态。
- 后端提供注册、JWT 登录、退出、共享检索和角色管理，详见[管理接口](docs/管理接口草案.md)。设置 QA_ALLOW_DEMO=1 可在本地使用演示身份。可选本地 BGE 语义检索和神经重排，详见[模型准备与配置](docs/B-检索与评测.md)。参阅[技术选型与环境](docs/技术选型与开发环境.md)。
- 密钥只在本机或受控密钥管理器配置。`.env.example` 仅含占位值。演示身份公开，服务只用于本机脱敏样本，禁止直接开放到公网。

## 文档处理与质量验证

在仓库根目录执行 `python start.py --setup` 安装含 PDF 和 DOCX 解析器的依赖。另支持 XLSX、Markdown 和 TXT。解析结果先导出到独立 JSON 文件，现有知识库保持不变。

- [导入示例、C 的调用方式和 RAGAS 复现步骤](docs/E-文档处理与评测.md)
- [50 题标准集](tests/qa50.csv) · [两组实测与缺陷记录](docs/E-测试报告.md) · [逐题指标](docs/E-逐题结果.csv)

## 检索联调

使用主工程的 `backend/app/ai/` 和 `tests/`。在仓库根目录启动。四轮上下文、三次检索上限、关键词与向量排名融合均已接入。首次下载不含模型权重。

|入口|用途|
|---|---|
|`tools/offline/start.cmd`|默认 baseline，BM25、TF-IDF 和规则重排。生成方式仍由 GENERATION_MODE 控制|
|`tools/offline/start.cmd --test`|运行根目录全量回归。缺少外部模型、语料或专用数据库时相应用例会跳过|
|`tools/tests/check-retrieval.cmd`|使用当前检索引擎对照基础和扩展检索集，结果保存在 data 目录|
|`tools/models/start-bge.cmd`|按[模型安装说明](docs/B-检索与评测.md)准备好模型后启动，使用本地 BGE、SQLite 向量缓存和离线摘录|
|`tools/models/start-hyde.cmd`|额外启用本地 Qwen 生成检索假设，见[HyDE 说明](docs/B-HyDE与独立验证.md)|

## 阅读器复核

本机 Mac 可运行 `zsh start-reader.command`，Windows 使用 `tools/models/start-reader.cmd`。详见[离线启动、评测与已知问题](docs/B-阅读器复核.md)。

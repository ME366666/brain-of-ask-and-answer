# 问答大脑 · V1.2 Agentic RAG

## 团队成员首次启动（Windows）

1. 安装 **Python 3.11 x64** 和 **Docker Desktop**，第一次打开 Docker Desktop 并等待 Linux 引擎就绪。首次安装依赖和下载镜像需要联网。
2. 克隆后双击根目录的 **start-course.cmd**，按提示创建本机管理员，密码输入时不会回显。脚本会准备 Python 环境和本机密钥，启动 MySQL、PostgreSQL + pgvector 并验证示例数据。
3. 打开 [问答大脑](http://127.0.0.1:8000/)，选择 **207 公司制度知识库**，试问“年假提前几天申请？”。

~~~powershell
git clone https://github.com/ME366666/brain-of-ask-and-answer.git
cd brain-of-ask-and-answer
.\start-course.cmd
~~~

不需要单独安装数据库、Node.js 或索取 SQL、密钥。每人独立建库，新机器用仓库内的虚构示例。已有课程库沿用原数据。以后仍用同一个脚本。详见 [双库配置、可选教师数据和启动排错](docs/课程双库.md)。

## 其他运行方式

在授权知识库中提问，查看回答及出处，按请求编号复查结果。本仓库可以独立运行。任务一提供检索、任务三调用评测都属于可选对接，双方协议还需确认。

### 开发环境启动

Windows x64 安装 Python 3.11。已有仓库的同学请先保存手头改动，在干净的 main 上执行 `git pull --ff-only origin main`。首次下载可执行以下命令。

```powershell
git clone https://github.com/ME366666/brain-of-ask-and-answer.git
cd brain-of-ask-and-answer
$env:GENERATION_MODE = 'extract'
$env:SEARCH_MODE = 'local'
python start.py --test
python start.py
```

以上命令要求 `python --version` 显示 3.11。首次安装从 PyPI 获取锁定依赖，仓库已附 Vue 构建结果。有完整 wheelhouse 的 Windows 分发包可离线安装。日常也可双击 `start.cmd`，默认 auto 会读取本机模型凭据，有凭据时可能联网计费。上面的 extract 命令可保证该终端启动的服务只摘录原文。仅监听本机，关闭服务按 Ctrl+C。

打开 [问答页](http://127.0.0.1:8000/) 或 [接口调试页](http://127.0.0.1:8000/docs)。[健康检查](http://127.0.0.1:8000/api/health) 可查看检索、数据库和生成模式。以下步骤使用默认样本。登录页可选“用演示身份浏览”（需启用 QA_ALLOW_DEMO）。真实账号需先由管理员授权，在问答页点“刷新权限”或从账号页返回即可更新。

|操作|预期|
|---|---|
|选“流程样本”，问“试用期员工如何申请年假？”|依次显示提交申请、主管审批，点开 [1] 能看到原文|
|同一会话问“他们要提前几天申请？”|库内缺依据，两次补查后拒答，无引用|
|切到人事制度，问“年假提前几天申请？”|第十九条，提前 5 个工作日|
|输入“模拟超时”|提示稍后重试，记录止于检索后的兜底|

## 现在可以并行开发

|负责人|先做什么|入口|
|---|---|---|
|A 栗紫蕾 · 架构|维护公共类型、状态图、生成、追踪、跨组协议，复核合并|[架构与分工](docs/架构与分工.md) · [模型配置](docs/A-生成与联调.md)|
|B 肖永乐 · 算法|维护多轮改写、双路召回、BGE 重排与向量索引，对照扩展题集复测|[本地检索](backend/app/ai/local.py) · [检索适配](backend/app/retrieval.py)|
|C 侯佳欣 · 后端|维护 JWT 登录、库授权和会话隔离，继续实现管理接口|[接口](docs/接口约定.md) · [数据设计](docs/数据库.md)|
|D 孟垂娟 · 前端|维护登录、注册、问答和成员授权，待接入角色管理等后续接口|[前端](frontend/src) · [待实现接口](docs/管理接口草案.md)|
|E 谢雪婷 · 测试与数据|[解析文档与复测](docs/E-文档处理与评测.md)，维护 50 题金标、指标和缺陷记录|[验收记录](docs/验收记录.md) · [评测和导出](docs/任务三对接.md)|

团队共用 `main`。各自建立本地工作分支，准备合入时再推送自己的分支并提 PR，A 统一评审。详细步骤见 [协作说明](CONTRIBUTING.md)。查看 [三轮安排](docs/首轮看板.md)、[故事清单](docs/backlog.csv) 和 [验证范围](docs/验证范围.md)。

## 选择运行方式

- `local` 默认使用随仓库提供的样本。支持导入自有片段，使用 BM25、TF-IDF 余弦和规则重排。`mock` 固定使用演示编号和主题向量。`http` 按[任务一协议](docs/任务一对接.md)请求独立服务，出错直接返回失败状态。
- 后端提供注册、JWT 登录、退出、内置库授权和撤权。新注册用户初始没有库权限，详见[账号与授权](docs/管理接口草案.md)。Vue 页面已接入登录、注册和成员授权页，`QA_ALLOW_DEMO=1` 时也可用演示身份浏览。可选本地 BGE 语义检索和神经重排，详见[模型准备与配置](docs/B-检索与评测.md)。参阅[技术选型与环境](docs/技术选型与开发环境.md)。
- 密钥只在本机或受控密钥管理器配置。`.env.example` 仅含占位值。演示身份公开，服务只用于本机脱敏样本，禁止直接开放到公网。

## 文档处理与质量验证

在仓库根目录执行 `python start.py --setup` 安装含 PDF 和 DOCX 解析器的依赖。Markdown 和 TXT 也可解析。解析结果先导出到独立 JSON 文件，现有知识库保持不变。

- [导入示例、C 的调用方式和 RAGAS 复现步骤](docs/E-文档处理与评测.md)
- [50 题标准集](tests/qa50.csv) · [两组实测与缺陷记录](docs/E-测试报告.md) · [逐题指标](docs/E-逐题结果.csv)

## 检索联调

使用主工程的 `backend/app/ai/` 和 `tests/`。在仓库根目录启动。四轮上下文、三次检索上限、关键词与向量排名融合均已接入。首次下载不含模型权重。

|入口|用途|
|---|---|
|`start.cmd`|默认 baseline，BM25、TF-IDF 和规则重排。生成方式仍由 GENERATION_MODE 控制|
|`start.cmd --test`|运行根目录全量回归。缺少外部模型、语料或专用数据库时相应用例会跳过|
|`check-retrieval.cmd`|使用当前检索引擎对照基础和扩展检索集，结果保存在 data 目录|
|`start-bge.cmd`|按[模型安装说明](docs/B-检索与评测.md)准备好模型后启动，使用本地 BGE、SQLite 向量缓存和离线摘录|
|`start-hyde.cmd`|额外启用本地 Qwen 生成检索假设，见[HyDE 说明](docs/B-HyDE与独立验证.md)|

## 阅读器复核

本机 Mac 可运行 `zsh start-reader.command`，Windows 使用 `start-reader.cmd`。详见[离线启动、评测与已知问题](docs/B-阅读器复核.md)。

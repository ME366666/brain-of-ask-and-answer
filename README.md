# 问答大脑 · T7-2 开发起点

企业员工选择知识库、提问、核对原文。首轮交付日为 **2026 年 12 月 25 日**。先跑通下面的三个问题，再按自己的名字领取任务。

## 当前版本 · A 的生成节点

默认模型为 DeepSeek-V4.1-Flash-1214，API 名称为 `deepseek-flash`。检测到密钥时，用户问题和已命中的证据会发往 DeepSeek 进行生成和复核，会产生费用。仅使用允许外发的测试内容。无密钥时保留离线摘录。切换、复测及密钥轮换见 [A 的开发与联调说明](docs/A-生成与联调.md)。

## 1　首次启动

**Windows x64，Python 3.11 64 位。** 将整个文件夹解压到本地短路径，例如 D:\work\qa-brain。双击 **start.cmd**。第一次会在本目录创建 .venv，安装依赖后浏览器打开 http://127.0.0.1:8000 。保持窗口开启，Ctrl+C 停止。目录包含编译好的 Vue 页面和 wheelhouse 离线包，不需要配置模型、Docker、Node 或企业账号就能演示。Python 本身需已安装。

在根目录打开 PowerShell 也可以逐步执行以下命令。若没有 py 启动器且 python 已是 3.11，请把 py -3.11 换成 python。

```powershell
py -3.11 start.py --test
py -3.11 start.py
```

- 测试使用内存数据库，不动个人对话。预期 47 项通过。应用使用 data/qa.sqlite3，首次运行自动创建。
- 如果端口已占用，执行 `py -3.11 start.py --port 8080`。访问对应端口的 /api/health 查看运行模式，/docs 查看接口。Swagger 的 Authorize 中输入 demo-alice。
- 单独从 Git 克隆时不包含 wheelhouse。可从发放包复制该目录，或联网让 pip 读取 requirements.txt。离线包仅适配 Windows x64 的 CPython 3.11。路径过长请先移动到短目录再建环境，勿复制他人的 .venv。
- 本版固定本地演示身份，前端使用 demo-alice。仅监听回环地址，不要部署到公网、共享服务器或接入正式企业数据。

## 2　自己验收一次

下列人事库样例用于离线验收。仅希望测试页面和检索的同学可在 PowerShell 执行 `$env:GENERATION_MODE="extract"` 后从该窗口运行 `py -3.11 start.py`。联网验证优先选“流程样本”。

|操作|应该看到什么|
|---|---|
|在人事制度库问“年休假需要提前几天申请？”|答复含“5 个工作日”。点开第十九条，核对原文。|
|切换到“流程样本”，问“试用期员工如何申请年假？”，接着问“他们要提前几天申请？”|首问显示提交和审批两步。追问因样本缺少天数而拒答，不能借用人事制度库的数字。|
|输入“模拟超时”|提示稍后重试。打开处理记录，流程在检索后进入兜底。|

数据来自项目《考勤与请假管理办法》和《员工手册》的 11 个条款，以及 1 条隔离的合成样本。样本都在 mock/chunks.json，测试不依赖原材料目录。演示使用 BM25、已标注主题向量、规则重排，并按配置使用 DeepSeek 生成复核或离线原文摘录。当前可以验证链路，尚未接入真实语义模型、企业登录或任务一生产服务。

## 3　每人第一件事

|成员|打开文件|首个可提交改动|
|---|---|---|
|A 栗紫蕾 · 架构|backend/app/graph.py、generation.py|维护生成与复核适配器、预算和回路，组织角色联调。|
|B 肖永乐 · 算法|backend/app/retrieval.py、mock/task1.py|先在独立端口验证双路响应，再对接授权测试库，替换主题向量和按片段 ID 的筛选。|
|C 侯佳欣 · 后端|backend/app/identity.py、storage.py、main.py、validation.py|与 B 核对鉴权，补过期与撤权测试。验证 MySQL 连接。|
|D 孟垂娟 · 前端|frontend/src/App.vue、api.js|用真实 SSE 测试发问、重复提交和错误提示，接入登录态。|
|E 谢雪婷 · 测试|tests/cases.csv、tests/test_examples.py|复跑 15 条样例，扩充边界用例，按请求编号记录预期和实答。|

[首轮看板](docs/首轮看板.md) 按 10 条故事分派交付和验收。[全部故事](docs/backlog.csv) 保留 T3 纵向编号及原始验收条件，另列建议主责和开发进度。批准表示团队接受需求。

## 4　开发命令

以下示例从仓库根目录执行。先运行一次 start.cmd 完成安装，再停止演示进程。修改 Python 后端时使用热重载。

```powershell
.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --reload --host 127.0.0.1 --port 8000
```

前端开发另开一个 PowerShell，使用 Node 22.12+ 和 npm。第一次 npm ci 需要 npm 仓库访问权限。访问 http://127.0.0.1:5173 ，Vite 把 /api 转发给 8000。要更新双击启动的页面，执行构建并重启后端。

```powershell
Set-Location frontend
npm.cmd ci
npm.cmd run dev
# 停止开发服务后
npm.cmd run build
```

```powershell
# 以下在项目根目录执行
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m scripts.contracts
git status --short
```

## 5　协作入口

- [架构、模块和六节点](docs/架构与分工.md) · [接口与共享状态](docs/接口约定.md) · [任务一联调及待确认事项](docs/任务一对接.md) · [双库配置](docs/数据库.md)
- [首轮看板](docs/首轮看板.md) · [测试和缺陷记录](docs/验收记录.md) · [工程验证范围](docs/验证范围.md)
- 已有[团队仓库](https://github.com/ME366666/brain-of-ask-and-answer)。每次联调前先确认使用同一提交或同一份代码，勿重新初始化。
- 每项任务一条分支，如 `git switch -c feat/US14-bm25`。提交写故事编号、改动和自测结果。推送本人分支，另一人复核后合并。协议字段变动需同步示例、自动测试和受影响人员。不要提交 .env、个人数据、.venv、node_modules 或 wheelhouse。

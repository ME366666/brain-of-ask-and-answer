# 团队协作

GitHub 只设一个长期主线 `main`，A 不替成员预建分支。每个人开始工作时自己建本地分支，准备合入时才需要把它推到 GitHub。可按故事或一组紧密相关的修改提交，避免把多轮任务积在同一分支。

## 第一次开发

先用 `git status` 确认工作区。以下示例是 B 的检索任务，其他成员换成自己的故事编号和内容。

```powershell
git switch main
git pull --ff-only origin main
git switch -c feat/US14-retrieval
```

已经在本地 main 开始写但尚未提交的同学，可以先执行 `git switch -c feat/US14-retrieval` 带走当前改动，再提交、同步。若本地 main 已有尚未推送的提交，先在该位置创建自己的工作分支保留提交，请 A 协助核对主线差异。不要强推或清空本地修改。

## 准备并入

```powershell
git status
git add backend/app/ai/local.py
git diff --cached
git commit -m "US14 完善关键词检索"
git fetch origin
git merge origin/main
py -3.11 start.py --test
git push -u origin HEAD
```

按实际改动逐个添加代码、测试及说明。遇到冲突先和文件负责人核对，解决后再测。前端改动在 frontend 下执行 `npm ci` 和 `npm run build`，一并更新 backend/web。共享字段改动先同 A 核对，再运行 `.\.venv\Scripts\python.exe -m scripts.contracts`。

在 GitHub 从自己的分支向 main 发起 PR。写清故事编号、改动范围、复现步骤、测试结果及尚未覆盖的场景。有界面变化附脱敏截图。A 复核接口兼容、失败路径和自动测试后合入。A 的公共基线更新直接同步主线，成员无需等待统一建分支。

禁止提交 .env、个人凭据、私有文档、评测原文、数据库、虚拟环境和 node_modules。PR 和截图也需去掉令牌。

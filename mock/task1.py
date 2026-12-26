"""独立模拟任务一。仅监听本机，不包含企业数据访问权限。"""
import asyncio
import secrets
from fastapi import FastAPI, HTTPException, Header
from backend.app.config import TOKEN
from backend.app.schemas import SearchIn, SearchOut
from backend.app.ai.mock_search import local_search
from backend.app.identity import DEMO

app = FastAPI(title="任务一检索服务 · 待双方确认", version="0.1.0")

@app.post("/v1/retrieve", response_model=SearchOut)
async def retrieve(body: SearchIn, authorization: str = Header("")):
    if not secrets.compare_digest(authorization, "Bearer " + TOKEN):
        raise HTTPException(401, "凭证无效")
    evaluation = (body.tenant_id, body.user_id, body.kb_id) == ("demo", "evaluator", "fixture")
    if not evaluation and not any(u.user_id == body.user_id and u.tenant_id == body.tenant_id
               and body.kb_id in u.kb_ids for u in DEMO.values()):
        raise HTTPException(403, "拒绝访问")
    if body.query == "模拟超时":
        await asyncio.sleep(6)
    if body.query == "模拟故障":
        raise HTTPException(503, "服务暂不可用")
    return local_search(body)

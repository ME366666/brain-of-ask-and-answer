from . import accounts, config
from .common.auth import credentials
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials
from .schemas import Identity

DEMO = {
    "demo-alice": Identity(tenant_id="demo", user_id="alice", kb_ids=["hr", "fixture", "enterprise"]),
    "demo-bob": Identity(tenant_id="demo", user_id="bob", kb_ids=["hr", "fixture", "enterprise"]),
    "demo-other": Identity(tenant_id="other", user_id="guest", kb_ids=["sandbox"]),
}
LABELS = {"enterprise": "企业实训资料", "hr": "人事制度", "fixture": "流程样本 · 缺失天数", "sandbox": "隔离测试库"}
security = credentials

async def current(auth: HTTPAuthorizationCredentials | None = Depends(security)) -> Identity:
    if accounts.ALLOW_DEMO and auth and auth.credentials in DEMO:
        actor = DEMO[auth.credentials]
        if config.COURSE:
            return actor
        from .services.knowledge_bases import active
        created = await active(actor.tenant_id).values_list("id", flat=True)
        return actor.model_copy(update={"kb_ids": sorted(set(actor.kb_ids).union(created))})
    user = (await accounts.resolve(auth)).account
    return Identity(tenant_id=user.tenant, user_id=user.id, kb_ids=user.kb_ids)


async def trace_actor(auth: HTTPAuthorizationCredentials | None = Depends(security)):
    """本地运维令牌只能查看 demo 请求摘要。C 接入角色鉴权时统一替换。"""
    if accounts.ALLOW_DEMO and auth and auth.credentials == "demo-ops":
        return Identity(user_id="ops", tenant_id="demo", kb_ids=["hr", "fixture", "enterprise"]), True
    return await current(auth), False


def authorize(user: Identity, kb_id: str):
    if kb_id not in user.kb_ids:
        raise HTTPException(403, "知识库不存在或已停用")

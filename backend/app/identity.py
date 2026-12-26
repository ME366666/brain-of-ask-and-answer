"""本地冒烟测试身份。C 接入组内身份与权限服务，外部身份映射可选。"""
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from .schemas import Identity

DEMO = {
    "demo-alice": Identity(tenant_id="demo", user_id="alice", kb_ids=["hr", "fixture"]),
    "demo-bob": Identity(tenant_id="demo", user_id="bob", kb_ids=["hr"]),
    "demo-other": Identity(tenant_id="other", user_id="guest", kb_ids=["sandbox"]),
}
LABELS = {"hr": "人事制度", "fixture": "流程样本 · 缺失天数", "sandbox": "隔离测试库"}
security = HTTPBearer(auto_error=False)

def current(auth: HTTPAuthorizationCredentials | None = Depends(security)) -> Identity:
    user = DEMO.get(auth.credentials if auth else "")
    if user is None:
        raise HTTPException(401, "登录凭证无效或已过期")
    return user

def trace_actor(auth: HTTPAuthorizationCredentials | None = Depends(security)):
    """本地运维令牌只能查看 demo 请求摘要。C 接入角色鉴权时统一替换。"""
    if auth and auth.credentials == "demo-ops":
        return Identity(user_id="ops", tenant_id="demo", kb_ids=["hr", "fixture"]), True
    return current(auth), False


def authorize(user: Identity, kb_id: str):
    if kb_id not in user.kb_ids:
        raise HTTPException(403, "无权访问此知识库")

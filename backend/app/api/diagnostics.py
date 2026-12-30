"""按当前主体和授权库隔离。评测凭证与普通聊天分离。"""
from secrets import compare_digest

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.security import HTTPAuthorizationCredentials

from .. import config, storage
from ..identity import authorize, security, trace_actor
from ..schemas import EvaluationIn, EvaluationOut, Identity, Trace
from ..services.observability import evaluate

router = APIRouter(prefix="/api", tags=["追踪与评测"])


def evaluator(auth: HTTPAuthorizationCredentials | None = Depends(security)) -> Identity:
    if not config.EVALUATION_TOKEN:
        raise HTTPException(404, "未启用评测")
    if not auth or not compare_digest(auth.credentials.encode(), config.EVALUATION_TOKEN.encode()):
        raise HTTPException(401, "评测凭证无效")
    return Identity(user_id="evaluator", tenant_id="demo", kb_ids=list(config.EVALUATION_KBS))


@router.post("/evaluation/query", response_model=EvaluationOut)
async def query(body: EvaluationIn, response: Response, actor: Identity = Depends(evaluator)):
    authorize(actor, body.kb_id)
    response.headers["Cache-Control"] = "no-store"
    from ..models.knowledge_base import KnowledgeBase
    if config.COURSE:
        from ..services.course import catalog
        if body.kb_id not in {str(k["id"]) for k in await catalog()}:
            raise HTTPException(403, "课程知识库不存在或已停用")
    elif await KnowledgeBase.filter(id=body.kb_id, tenant=actor.tenant_id, retired_at__isnull=False).exists():
        raise HTTPException(403, "知识库已停用")
    return await evaluate(actor, body, managed=True)


@router.get("/requests/{request_id}", response_model=Trace)
async def trace(request_id: str, access: tuple[Identity, bool] = Depends(trace_actor)):
    actor, ops = access
    permitted = storage.Turn.filter(request_id=request_id, session__tenant=actor.tenant_id,
                                    session__kb_id__in=storage.scope_ids(actor))
    if not ops:
        permitted = permitted.filter(session__owner=actor.user_id)
    turn = await permitted.first()
    if not turn:
        raise HTTPException(404, "请求不存在或无权查看")
    record = await storage.RunLog.filter(turn_id=turn.id).first()
    if record:
        return Trace.model_validate(record.summary)
    # 升级前保存的会话仍可追踪，不编造当时的计量。
    old = turn.result
    return Trace(request_id=request_id, trace=old["trace"], retries=old["rounds"] - 1,
                 status=old["status"], cause=old["status"], latency_ms=None, search=None,
                 generation=None, model=None, token_usage=None, extract_chars=None)

"""C 负责会话持久化。只落库最终答复，不保存草稿或推送中的残缺正文。"""
import uuid
from . import config
from .services import course
from fastapi import HTTPException
from tortoise import Model, fields
from tortoise.expressions import Q, Subquery
from tortoise.transactions import in_transaction
from .models.document import Feedback
from .schemas import Ask, Identity, Result, Trace
from .identity import authorize
from .ai.queries import history_context
from .ai import leave, dialogue

class Session(Model):
    id = fields.CharField(max_length=32, primary_key=True)
    tenant = fields.CharField(max_length=80)
    owner = fields.CharField(max_length=80)
    kb_id = fields.CharField(max_length=80)
    title = fields.CharField(max_length=80)
    created = fields.DatetimeField(auto_now_add=True)

class Turn(Model):
    id = fields.IntField(primary_key=True)
    session = fields.ForeignKeyField("models.Session", related_name="turns")
    request_id = fields.CharField(max_length=32, unique=True)
    question = fields.TextField()
    result = fields.JSONField()

class RunLog(Model):
    turn = fields.OneToOneField("models.Turn", related_name="run_log", primary_key=True)
    summary = fields.JSONField()


# A shared conversation follows the tenant catalog as libraries are added.
# Older installations stored all:<catalog hash>. Keep those conversations
# available to their original owner, and recheck sources before reuse.
SHARED_SCOPE = "all:shared"


def catalog_scope(actor, prefix=""):
    allowed = Q(**{prefix + "kb_id__in": actor.kb_ids})
    if actor.kb_ids:
        allowed |= Q(**{prefix + "kb_id__startswith": "all:"})
    return allowed


def owned(actor: Identity):
    return Session.filter(catalog_scope(actor), tenant=actor.tenant_id, owner=actor.user_id)


def accessible_turns(actor: Identity, *, ops=False):
    turns = Turn.filter(catalog_scope(actor, "session__"), session__tenant=actor.tenant_id)
    return turns if ops else turns.filter(session__owner=actor.user_id)


def source_current(actor, result, source):
    kb = source["kb_id"]
    hub = result.get("_hub_bases", {}).get(kb, result.get("_hub_base"))
    return (source["tenant_id"] == actor.tenant_id and kb in actor.kb_ids
            and hub == config.course_hub_id(actor.tenant_id, kb))


async def load_session(actor: Identity, sid: str, *, lock=False):
    query = owned(actor).filter(id=sid)
    session = await (query.select_for_update() if lock else query).first()
    if not session:
        raise HTTPException(404, "会话不存在或已无权限")
    return session


async def delete_session(actor: Identity, sid: str):
    async with in_transaction():
        session = await load_session(actor, sid, lock=True)
        if config.COURSE:
            await course.delete_session(session)
        # Feedback is keyed by request ID. Turn and RunLog cascade via foreign keys.
        requests = Turn.filter(session_id=session.id).values("request_id")
        await Feedback.filter(request_id__in=Subquery(requests)).delete()
        await session.delete()


async def recent_context(sid: str, hub_base: str | None = None, *, online=False, actor: Identity | None = None, hints=None) -> str:
    """中断记录保留在时间线，但不占用四轮追问窗口。"""
    recent = []
    query = Turn.filter(session_id=sid)
    while len(recent) < 4:
        batch = await query.order_by("-id").limit(8).only("id", "question", "result")
        for turn in batch:
            status = turn.result["status"]
            if status == "interrupted":
                continue
            # Do not forward a previous library's questions after a mapping change.
            if turn.result.get("_hub_base") != hub_base:
                return history_context(recent)
            if actor and any(not source_current(actor, turn.result, c) for c in turn.result.get("citations", ())):
                return history_context(recent)
            # Offline questions must never become implicit input to an online request.
            if online and (turn.result.get("agent") or {}).get("mode", turn.result.get("_mode")) != config.GENERATION:
                return history_context(recent)
            if status != "answered":
                # Retain only a neutral clarification marker, never refused user text.
                if not recent and turn.result.get("answer") == leave.ASK_TYPE and (
                        turn.result.get("agent") or {}).get("outcome") == "clarify":
                    return "一年有多少假期"
                # Retain only a pending leave duration, not a refused prompt.
                info = turn.result.get("agent") or {}
                if not recent and info.get("outcome") == "clarify" and turn.result.get("answer") == leave.CLARIFY:
                    days = leave.DAYS.search(leave.normalize(turn.question))
                    if days:
                        return f"请假{days[1]}天"
                return history_context(recent)
            if hints is not None and not recent:
                hints["after_guide"] = (turn.result.get("agent") or {}).get("outcome") == "guide"
            if hints is not None and "guide_topic" not in hints:
                kind = dialogue.route(turn.question)[0]
                if kind not in ("explain", "brief"):
                    hints["guide_topic"] = kind if (turn.result.get("agent") or {}).get("outcome") == "guide" else ""
            recent.append(turn)
            if len(recent) == 4:
                break
        if len(batch) < 8:
            break
        query = Turn.filter(session_id=sid, id__lt=batch[-1].id)
    return history_context(recent)


async def prepare(actor: Identity, ask: Ask):
    scopes = ()
    stored_id = ask.kb_id
    if ask.kb_id == config.ALL_KB:
        if not actor.kb_ids:
            raise HTTPException(403, "暂无可用资料，请联系管理员添加知识库")
        scopes = tuple(sorted(set(actor.kb_ids)))
        stored_id = SHARED_SCOPE
    else:
        authorize(actor, ask.kb_id)
    online = config.request_online(dict(mode=ask.mode, scopes=scopes, kb_id=ask.kb_id))
    if ask.mode == "deepseek" and (not online or config.GENERATION != "deepseek" or not config.API_KEY):
        raise HTTPException(409, "服务端未启用 DeepSeek，请切换到离线模式。")
    if ask.mode == "extract" and config.DASH_ON:
        raise HTTPException(409, "百炼检索环境不支持离线运行，请使用双库正式入口。")
    if ask.session_id:
        session = await load_session(actor, ask.session_id)
        if session.kb_id != stored_id and not (scopes and session.kb_id.startswith("all:")):
            raise HTTPException(409, "切换知识库后请新建会话")
    else:
        async with in_transaction():
            session = await Session.create(id=uuid.uuid4().hex, tenant=actor.tenant_id,
                                           owner=actor.user_id, kb_id=stored_id, title=ask.question[:40])
            if config.COURSE:
                await course.new_session(session)
    hints = {}
    previous = await recent_context(session.id, config.course_hub_id(actor.tenant_id, session.kb_id),
                                    online=online, actor=actor, hints=hints)
    return dict(mode=config.GENERATION if online else "extract", managed_corpus=True, actor=actor, session_id=session.id, kb_id=ask.kb_id, scopes=scopes,
                request_id=uuid.uuid4().hex, question=ask.question, previous=previous, enhance=ask.mode == "deepseek", **hints,
                rounds=0, used=0, reason="")

async def save(question: str, result: Result, summary: Trace):
    saved = result.model_dump()
    if not result.agent and summary:
        saved["_mode"] = summary.generation
    async with in_transaction():
        # Another tab may have deleted this session during generation.
        session = await Session.filter(id=result.session_id).select_for_update().first()
        if not session:
            raise HTTPException(404, "会话已删除，请新建会话")
        if config.COURSE and result.citations:
            first = result.citations[0]
            hub_base = config.course_hub_id(first.tenant_id, first.kb_id)
            if session.kb_id.startswith("all:"):
                saved["_hub_bases"] = {c.kb_id: config.course_hub_id(c.tenant_id, c.kb_id)
                                       for c in result.citations}
            elif hub_base:
                saved["_hub_base"] = hub_base
        turn = await Turn.create(session_id=result.session_id, request_id=result.request_id,
                                 question=question, result=saved)
        await RunLog.create(turn=turn, summary=summary.model_dump())
        if config.COURSE:
            await course.record(question, turn.result, summary.latency_ms)

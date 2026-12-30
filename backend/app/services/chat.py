"""Run the existing graph and revalidate access before releasing its answer."""
import logging

from anyio import CancelScope
from fastapi import HTTPException

from .. import config, storage
from . import course
from tortoise.transactions import in_transaction
from ..graph import events
from ..identity import authorize, current
from .library import removed


async def recheck(state, auth, result):
    actor = await current(auth)
    original = state["actor"]
    if (actor.user_id, actor.tenant_id) != (original.user_id, original.tenant_id):
        raise HTTPException(403, "账号已变更")
    scopes = set(state.get("scopes") or [state["kb_id"]])
    if state.get("scopes") and not scopes.issubset(actor.kb_ids):
        raise HTTPException(403, "资料已停用，请重新提问")
    if not state.get("scopes"):
        authorize(actor, state["kb_id"])
    for kb in {c.kb_id for c in result.citations}:
        if kb not in scopes:
            raise HTTPException(403, "引用超出查询范围")
        hidden = await removed(actor.tenant_id, kb)
        if any(c.kb_id == kb and (c.doc_id in hidden or c.tenant_id != actor.tenant_id)
               for c in result.citations):
            raise HTTPException(403, "引用资料已不可用")


async def checked_events(state, run, auth):
    try:
        async for kind, value in events(state, run):
            if kind == "progress":
                yield kind, value
            elif kind == "result":
                await recheck(state, auth, value)
                yield kind, value
                return
    except HTTPException:
        raise
    except Exception as exc:
        logging.getLogger("uvicorn.error").error("QA %s: %s", state["request_id"], type(exc).__name__)
    raise HTTPException(503, "问答服务暂时不可用，请稍后重试")


async def interrupted(state):
    # Never store an unverified draft or partial answer.
    with CancelScope(shield=True):
        async with in_transaction():
            if not await storage.Session.filter(id=state["session_id"]).select_for_update().first():
                return
            turn, created = await storage.Turn.get_or_create(
                request_id=state["request_id"],
                defaults={"session_id": state["session_id"], "question": state["question"],
                          "result": {"request_id": state["request_id"], "session_id": state["session_id"],
                                     "answer": "本轮已中断，请重试。", "status": "interrupted",
                                     "trace": [], "rounds": 1, "citations": []}})
            if config.COURSE and created:
                await course.record(turn.question, turn.result)

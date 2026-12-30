import asyncio
import json
import logging
import httpx
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import Field

from .. import storage, config
from ..services import knowledge_hub
from ..identity import current, security
from ..models.document import Feedback
from ..schemas import Ask, DTO, Identity, Result
from tortoise.transactions import in_transaction
from ..services import course, library
from ..services.chat import checked_events, interrupted, recheck
from ..services.observability import Run

router = APIRouter()


class ChatAccess(DTO):
    ready: bool
    local_only: bool
    examples: list[str]


@router.get("/api/chat/access")
async def chat_access(actor: Identity = Depends(current)) -> ChatAccess:
    """The chat screen does not need a catalog of individual libraries."""
    ids = set(actor.kb_ids)
    hr = bool(ids & {"hr", "207"})
    enterprise = config.ENTERPRISE_ID in ids
    examples = []
    if hr and enterprise:
        examples = ["年假提前几天申请？ERR-3011 如何处理？", "NET 慢闪是什么意思？", "请两天假需要谁审批？",
                    "漏打卡怎么补卡？", "普通员工去北京出差住宿上限是多少？", "研发岗位试用期工资是多少？"]
    elif hr:
        examples = ["年休假需要提前几天申请？", "请两天假需要谁审批？", "漏打卡怎么补卡？", "研发岗位试用期工资是多少？"]
        if config.AGENTIC:
            examples.extend(["婚假有多少天？研发岗位试用期工资是多少？", "病假需要哪些材料？申请病假要提前几天？"])
    elif enterprise:
        examples = ["ERR-3011 的触发条件是什么？", "NET 慢闪是什么意思？",
                    "普通员工去北京出差住宿上限是多少？", "ERR-5021 怎么处理？整机质保多久？"]
    elif "fixture" in ids:
        examples = ["试用期员工如何申请年假？", "年休假要提前几天申请？"]
    return ChatAccess(ready=bool(ids), local_only=any(not config.online_for(k) for k in ids), examples=examples)


class Rating(DTO):
    rating: Literal["up", "down"]
    comment: str = Field(default="", max_length=500)


@router.put("/api/requests/{request_id}/feedback")
async def feedback(request_id: str, body: Rating, actor: Identity = Depends(current)):
    turn = await storage.Turn.filter(request_id=request_id, session__tenant=actor.tenant_id,
                                     session__owner=actor.user_id, session__kb_id__in=storage.scope_ids(actor)).first()
    if not turn or turn.result["status"] != "answered":
        raise HTTPException(404, "没有可评价的回答")
    if turn.result["citations"]:
        hidden = await hidden_docs(actor, turn.result, {})
        if library.redacted(turn.result, hidden)["status"] != "answered":
            raise HTTPException(404, "引用资料已移除")
    async with in_transaction():
        await storage.load_session(actor, turn.session_id, lock=True)
        if config.COURSE:
            await course.feedback(request_id, actor.user_id, body)
        await Feedback.update_or_create(request_id=request_id, defaults=body.model_dump())
    return body


@router.get("/api/agent/usage")
async def usage(actor: Identity = Depends(current)):
    # Scope is identical to the session list. Only return aggregates.
    turns = await storage.Turn.filter(
        session__tenant=actor.tenant_id, session__owner=actor.user_id,
        session__kb_id__in=storage.scope_ids(actor)).order_by("-id").limit(100).values_list("result", flat=True)
    rows = [t["agent"] for t in turns if t.get("agent")]
    return dict(questions=len(rows), calls=sum(r["calls"] for r in rows),
                tokens=sum(r["tokens"] for r in rows),
                failures=sum(r["outcome"] in ("timeout", "unavailable", "budget") for r in rows),
                avg_ms=round(sum(r["elapsed_ms"] for r in rows) / max(1, len(rows))))


@router.get("/api/sessions")
async def sessions(page: int = Query(1, ge=1), size: int = Query(20, ge=1, le=100),
                   actor: Identity = Depends(current)):
    items = await storage.owned(actor).order_by("-created", "-id").offset((page-1)*size).limit(size).values(
        "id", "kb_id", "title", "created")
    for item in items:
        if item["kb_id"].startswith("all:"):
            item["kb_id"] = config.ALL_KB
    return items


async def hidden_docs(actor, result, cache):
    hidden = set()
    for c in result["citations"]:
        kb = c["kb_id"]
        if kb not in actor.kb_ids:
            raise HTTPException(403, "知识库授权已变化")
        if kb not in cache:
            cache[kb] = await library.removed(actor.tenant_id, kb)
        if c["doc_id"] in cache[kb]:
            hidden.add(c["doc_id"])
    return hidden



@router.delete("/api/sessions/{sid}", status_code=204)
async def delete_session(sid: str, actor: Identity = Depends(current)):
    await storage.delete_session(actor, sid)


@router.get("/api/sessions/{sid}/messages")
async def messages(sid: str, page: int = Query(1, ge=1), size: int = Query(50, ge=1, le=100),
                   actor: Identity = Depends(current)):
    session = await storage.load_session(actor, sid)
    rows = await storage.Turn.filter(session_id=sid).order_by("id").offset((page-1)*size).limit(size).values(
        "question", "result")
    cache = {}
    for row in rows:
        row["result"].pop("_hub_base", None)
        row["result"].pop("_mode", None)
        row["result"].pop("_hub_bases", None)
        hidden = await hidden_docs(actor, row["result"], cache)
        row["result"] = library.redacted(row["result"], hidden)
    visible = {row["result"]["request_id"]: row for row in rows
               if row["result"]["status"] == "answered"}
    if visible:
        ratings = await Feedback.filter(request_id__in=list(visible)).values("request_id", "rating", "comment")
        for vote in ratings:
            visible[vote["request_id"]]["rating"] = vote["rating"]
            if vote["comment"]:
                visible[vote["request_id"]]["comment"] = vote["comment"]
    return rows

@router.get("/api/citations/{request_id}/{index}")
async def citation(request_id: str, index: int, actor: Identity = Depends(current), context: bool = False):
    turn = await storage.Turn.filter(request_id=request_id, session__tenant=actor.tenant_id,
                                     session__owner=actor.user_id, session__kb_id__in=storage.scope_ids(actor)).first()
    if turn is None or not 1 <= index <= len(turn.result["citations"]):
        raise HTTPException(404, "未找到可访问的引用")
    source = turn.result["citations"][index-1]
    if source["kb_id"] not in actor.kb_ids or source["doc_id"] in await library.removed(actor.tenant_id, source["kb_id"]):
        raise HTTPException(404, "引用资料已移除")
    hub_base = turn.result.get("_hub_bases", {}).get(source["kb_id"], turn.result.get("_hub_base"))
    if hub_base and hub_base != config.course_hub_id(actor.tenant_id, source["kb_id"]):
        raise HTTPException(409, "知识中枢映射已变化，无法核对原始引用")
    if config.MODE == "http" or hub_base:
        try:
            return await knowledge_hub.source_detail(source)
        except (httpx.TimeoutException, TimeoutError):
            raise HTTPException(504, "来源查询超时，请稍后重试") from None
        except (ValueError, KeyError, TypeError, httpx.HTTPStatusError):
            raise HTTPException(409, "原文已变化或暂不可用，请重新提问") from None
        except httpx.HTTPError:
            raise HTTPException(503, "知识中枢暂不可用") from None
    if context:
        # Only expose adjacent passages from the same accessible document.
        if config.MODE == "mock":
            from ..ai.mock_search import CORPUS
            chunks = CORPUS
        else:
            chunks = await library.rows(actor.tenant_id, source["kb_id"])
        doc = [c for c in chunks if c.tenant_id == actor.tenant_id
               and c.kb_id == source["kb_id"] and c.doc_id == source["doc_id"]]
        matches = [i for i, c in enumerate(doc) if c.chunk_id == source["chunk_id"]]
        if (len(matches) != 1 or not source.get("location", "").strip()
                or any(getattr(doc[matches[0]], k) != source[k] for k in ("text", "location", "title"))):
            raise HTTPException(409, "原文或位置已变化，无法定位，请重新提问")
        pos = matches[0]
        return {**source, "passages": doc[max(0, pos-3):pos+4]}
    return source

@router.post("/api/chat", response_model=Result)
async def chat(ask: Ask, actor: Identity = Depends(current), auth=Depends(security)):
    state = await storage.prepare(actor, ask)
    run = Run()
    async for kind, value in checked_events(state, run, auth):
        if kind == "result":
            await storage.save(ask.question, value, run.summary)
            return value

def packet(kind, data):
    return f"event: {kind}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"

@router.post("/api/chat/stream", response_class=StreamingResponse,
          responses={200: {"content": {"text/event-stream": {}}}})
async def stream(ask: Ask, actor: Identity = Depends(current), auth=Depends(security)):
    state = await storage.prepare(actor, ask)
    run = Run()
    async def send():
        try:
            async for kind, value in checked_events(state, run, auth):
                if kind == "progress":
                    yield packet(kind, value)
                elif kind == "result":
                    if value.status == "answered":
                        for offset, char in enumerate(value.answer):
                            if offset and offset % 32 == 0:
                                await recheck(state, auth, value)
                            yield packet("delta", {"text": char})
                            await asyncio.sleep(.009)
                    await recheck(state, auth, value)
                    await storage.save(ask.question, value, run.summary)
                    yield packet("done", value.model_dump())
                    return
        except HTTPException as exc:
            await interrupted(state)
            yield packet("error", {"request_id": state["request_id"], "message": exc.detail,
                                   "status": exc.status_code})
        except (asyncio.CancelledError, GeneratorExit):
            await interrupted(state)
            raise
        except Exception:
            await interrupted(state)
            logging.getLogger("uvicorn.error").warning("stream failed %s", state["request_id"])
            yield packet("error", {"request_id": state["request_id"], "message": "请求失败，请重试"})
    return StreamingResponse(send(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})

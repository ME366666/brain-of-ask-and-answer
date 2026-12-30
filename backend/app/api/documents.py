from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Response, UploadFile

from .. import config
from ..schemas import DTO
from ..services import knowledge_hub, library
from ..services.knowledge_bases import BUILTINS, active
from .users import admin

router = APIRouter(prefix="/api/knowledge-bases/{kb_id}/documents", tags=["文档管理"])


async def manager(kb_id: str, actor=Depends(admin)):
    if kb_id not in BUILTINS.get(actor.tenant, ()) and not await active(actor.tenant).filter(id=kb_id).exists():
        raise HTTPException(404, "知识库不存在")
    return actor


async def reader(kb_id: str, actor=Depends(manager)):
    if config.MODE not in ("local", "course"):
        raise HTTPException(409, "请在 local 或 course 模式读取文档")
    return actor


async def local_manager(kb_id: str, actor=Depends(manager)):
    if config.course_hub_id(actor.tenant, kb_id):
        raise HTTPException(409, "此库由知识中枢提供检索，请在第一组平台管理文档")
    if config.MODE not in ("local", "course"):
        raise HTTPException(409, "请在 local 检索模式管理本地文档")
    return actor


@router.post("", status_code=202)
async def upload(kb_id: str, file: UploadFile, tasks: BackgroundTasks, background: bool = False,
                 actor=Depends(local_manager)):
    return await library.upload(actor, kb_id, file, tasks if background else None)


async def inventory(tenant, kb_id):
    hub = config.course_hub_id(tenant, kb_id)
    if hub:
        return await knowledge_hub.read_documents(hub)
    return await library.inventory(tenant, kb_id)


@router.get("")
async def documents(kb_id: str, page: int = Query(1, ge=1), size: int = Query(20, ge=1, le=100),
                    actor=Depends(reader)):
    items = await inventory(actor.tenant, kb_id)
    return {"items": items[(page-1)*size:page*size], "total": len(items)}


@router.get("/{key}")
async def detail(kb_id: str, key: str, actor=Depends(reader)):
    items = await inventory(actor.tenant, kb_id)
    for item in items:
        if item["id"] == key:
            return item
    raise HTTPException(404, "文档不存在")


class DocumentContent(DTO):
    id: str
    name: str
    source: Literal["parsed", "chunks"]
    text: str


@router.get("/{key}/content", summary="管理员阅读文档全文")
async def content(kb_id: str, key: str, response: Response, actor=Depends(reader)) -> DocumentContent:
    response.headers["Cache-Control"] = "no-store"
    hub = config.course_hub_id(actor.tenant, kb_id)
    if hub:
        return await knowledge_hub.read_documents(hub, key)
    return await library.document_content(actor.tenant, kb_id, key)


@router.delete("/{key}", status_code=204)
async def delete(kb_id: str, key: str, actor=Depends(local_manager)):
    await library.discard(actor.tenant, kb_id, key)


@router.get("/analysis/quality")
async def quality(kb_id: str, actor=Depends(local_manager)):
    """Aggregate per-library activity without exposing individual questions or accounts."""
    import re
    from collections import Counter
    from tortoise.expressions import Q
    from ..storage import Turn
    from ..models.document import Feedback

    docs = await library.inventory(actor.tenant, kb_id)
    chunks = await library.rows(actor.tenant, kb_id)
    copies = Counter("".join(c.text.split()) for c in chunks if len(c.text.strip()) >= 20)
    recent = await Turn.filter(
        Q(session__kb_id=kb_id) | Q(session__kb_id__startswith="all:"),
        session__tenant=actor.tenant,
    ).order_by("-id").limit(200).values("question", "result", "request_id", "session__kb_id")
    hidden = await library.removed(actor.tenant, kb_id)
    counts, gaps, times, ids = Counter(), Counter(), [], []
    for item in recent:
        sources = [c for c in item["result"]["citations"] if c["kb_id"] == kb_id]
        if item["session__kb_id"] != kb_id and not sources:
            continue
        if any(c["doc_id"] in hidden for c in sources):
            continue
        result = item["result"]
        info = result.get("agent") or {}
        outcome = info.get("outcome") or result["status"]
        if outcome == "guide":
            continue
        counts[outcome] += 1
        ids.append(item["request_id"])
        if info.get("elapsed_ms") is not None:
            times.append(info["elapsed_ms"])
        if outcome in ("partial", "refused", "conflict"):
            topics = set(re.findall("住宿|报销|出差|年假|年休假|病假|婚假|质保|保修|故障|请假|工资|离职|培训|考勤|ERR-", item["question"]))
            gaps.update(topics or {"其他"})
    votes = await Feedback.filter(request_id__in=ids).values_list("rating",flat=True) if ids else []
    return dict(documents=len(docs), chunks=len(chunks), failed=sum(d["status"]=="failed" for d in docs),
                duplicate=sum(n-1 for n in copies.values()), total=len(ids), outcomes=counts,
                gaps=gaps.most_common(5), average=round(sum(times)/len(times)) if times else None,
                positive=votes.count("up"), votes=len(votes))

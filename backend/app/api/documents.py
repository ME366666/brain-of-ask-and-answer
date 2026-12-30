from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, UploadFile

from .. import config
from ..services import library
from ..services.knowledge_bases import BUILTINS, active
from .users import admin

router = APIRouter(prefix="/api/knowledge-bases/{kb_id}/documents", tags=["文档管理"])


async def manager(kb_id: str, actor=Depends(admin)):
    if kb_id not in BUILTINS.get(actor.tenant, ()) and not await active(actor.tenant).filter(id=kb_id).exists():
        raise HTTPException(404, "知识库不存在")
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


@router.get("")
async def documents(kb_id: str, page: int = Query(1, ge=1), size: int = Query(20, ge=1, le=100),
                    actor=Depends(local_manager)):
    items = await library.inventory(actor.tenant, kb_id)
    return {"items": items[(page-1)*size:page*size], "total": len(items)}


@router.get("/{key}")
async def detail(kb_id: str, key: str, actor=Depends(local_manager)):
    for item in await library.inventory(actor.tenant, kb_id):
        if item["id"] == key:
            return item
    raise HTTPException(404, "文档不存在")


@router.delete("/{key}", status_code=204)
async def delete(kb_id: str, key: str, actor=Depends(local_manager)):
    await library.discard(actor.tenant, kb_id, key)
